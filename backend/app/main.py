"""CodeLens web application: REST API under /api and the built React frontend at /."""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import models  # noqa: F401  (registers the tables)
from sqlalchemy import text

from .db import IS_SQLITE, SERVERLESS, Base, SessionLocal, engine
from .routers import admin, assignments, auth, courses, insight, submissions
from .seed import seed
from .services.feedback import CatalogManager
from .services.queue import workers
from .services.sandbox import LanguageRegistry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))


def repair_unstarted_runs(db, limit: int = 25):
    """Re-judges work that failed only because the sandbox could not start a program (exit 127, 0 ms),
    e.g. data created before a runner fix was deployed. Expected outputs are regenerated first."""
    from sqlalchemy import select
    from . import models as m
    from .services.assessment import ReferenceManager
    from .services.queue import TicketManager

    bad = select(m.TestResult.submission_id).where(m.TestResult.exit_code == 127, m.TestResult.runtime_ms == 0)
    subs = db.scalars(select(m.Submission).where(m.Submission.id.in_(bad)).limit(limit)).all()
    broken_tests = db.scalars(select(m.TestCase).where(m.TestCase.suspect.is_(True), m.TestCase.expected_output == "")).all()
    for a_id in {t.assignment_id for t in broken_tests}:
        try:
            ReferenceManager.generate_expected(db, db.get(m.Assignment, a_id))
        except Exception as exc:
            db.rollback()
            logging.warning("repair: expected outputs for assignment %s not regenerated: %s", a_id, getattr(exc, "detail", exc))
    for sub in subs:
        sub.status = "queued"
        db.commit()
        TicketManager.enqueue(db, sub)
    if subs:
        logging.info("repair: re-judged %d submissions", len(subs))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Several serverless instances can cold-start at once: one Postgres advisory lock makes setup run once.
    with engine.connect() as lock_conn:
        if not IS_SQLITE:
            lock_conn.execute(text("SELECT pg_advisory_lock(251251)"))
        try:
            Base.metadata.create_all(engine)
            with SessionLocal() as db:
                LanguageRegistry.load_config_file(db)
                CatalogManager.seed(db)
                if os.getenv("SEED_DEMO", "true").lower() != "false":
                    seed(db)
                repair_unstarted_runs(db)
        finally:
            if not IS_SQLITE:
                lock_conn.execute(text("SELECT pg_advisory_unlock(251251)"))
                lock_conn.commit()
    if not SERVERLESS and os.getenv("START_WORKERS", "true").lower() != "false":
        workers.start()
    yield


app = FastAPI(title="CodeLens API", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])

for r in (auth.router, courses.router, assignments.router, submissions.router, insight.router, admin.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"status": "ok"}


# On Vercel the built frontend lives in /public (served by the CDN); only the SPA entry page is bundled here.
SPA_INDEX = STATIC_DIR / "index.html" if (STATIC_DIR / "index.html").exists() else Path(__file__).with_name("spa_index.html")

if SPA_INDEX.exists():
    if (STATIC_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        f = STATIC_DIR / path
        if path and STATIC_DIR.exists() and f.is_file():
            return FileResponse(f)
        return FileResponse(SPA_INDEX)
