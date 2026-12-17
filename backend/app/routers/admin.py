"""IPlatform port (Admin): users (4.1), settings and languages (4.2, FR21), audit log (4.3),
statistics (4.4), monitoring (FR24), e-mail outbox. Also the IAccount notifications endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import SERVERLESS, get_db
from ..services.identity import AccountManager, admin_only, current_user
from ..services.platform import AuditLogManager, SettingsManager, StatisticsManager
from ..services.queue import QueueStatsManager, workers
from .common import iso, user_json

router = APIRouter(prefix="/api", tags=["admin"])


class UserIn(BaseModel):
    email: str
    name: str
    role: str
    password: str


class UserUpdate(BaseModel):
    role: str | None = None
    active: bool | None = None
    name: str | None = None


class LanguageIn(BaseModel):
    key: str
    name: str
    file_name: str
    compile_cmd: str = ""
    run_cmd: str
    enabled: bool = True


# ----- Notifications (IAccount) -----
@router.get("/notifications")
def notifications(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    rows = db.scalars(select(m.Notification).where(m.Notification.user_id == user.id).order_by(m.Notification.id.desc()).limit(100)).all()
    return [{"id": n.id, "kind": n.kind, "message": n.message, "link": n.link, "read": n.read, "created_at": iso(n.created_at)} for n in rows]


@router.post("/notifications/read-all")
def read_all(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    for n in db.scalars(select(m.Notification).where(m.Notification.user_id == user.id, m.Notification.read.is_(False))):
        n.read = True
    db.commit()
    return {"ok": True}


@router.put("/notifications/{nid}/read")
def read_one(nid: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    n = db.get(m.Notification, nid)
    if n and n.user_id == user.id:
        n.read = True
        db.commit()
    return {"ok": True}


# ----- Users -----
@router.get("/admin/users")
def users(q: str = "", role: str = "", db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    stmt = select(m.User).order_by(m.User.id)
    if role:
        stmt = stmt.where(m.User.role == role)
    if q:
        stmt = stmt.where(m.User.email.ilike(f"%{q}%") | m.User.name.ilike(f"%{q}%"))
    return [user_json(u) for u in db.scalars(stmt)]


@router.post("/admin/users")
def create_user(body: UserIn, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    if len(body.password) < 8:
        raise HTTPException(400, "Password must have at least 8 characters.")
    return user_json(AccountManager.create(db, admin, body.email, body.name, body.role, body.password))


@router.put("/admin/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    u = db.get(m.User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    if u.id == admin.id and (body.active is False or (body.role and body.role != "admin")):
        raise HTTPException(400, "You cannot deactivate or demote your own account.")
    if body.name:
        u.name = body.name
        db.commit()
    if body.role and body.role != u.role:
        AccountManager.set_role(db, admin, u, body.role)
    if body.active is not None and body.active != u.active:
        AccountManager.set_active(db, admin, u, body.active)
    return user_json(u)


@router.delete("/admin/users/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    u = db.get(m.User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    if u.id == admin.id:
        raise HTTPException(400, "You cannot delete your own account.")
    if db.scalar(select(m.Course).where(m.Course.owner_id == u.id)):
        raise HTTPException(400, "This user owns courses. Deactivate the account instead.")
    AuditLogManager.record(db, admin, "user_deleted", u.email)
    db.delete(u)
    db.commit()
    return {"ok": True}


# ----- Settings & languages -----
@router.get("/admin/settings")
def settings(db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    return SettingsManager.all(db)


@router.put("/admin/settings")
def save_settings(body: dict, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    for k, v in body.items():
        SettingsManager.set(db, k, str(v))
    AuditLogManager.record(db, admin, "settings_changed", ", ".join(f"{k}={v}" for k, v in body.items()))
    db.commit()
    return SettingsManager.all(db)


@router.get("/languages")
def languages(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return [{"id": l.id, "key": l.key, "name": l.name, "file_name": l.file_name, "compile_cmd": l.compile_cmd,
             "run_cmd": l.run_cmd, "enabled": l.enabled} for l in db.scalars(select(m.Language).order_by(m.Language.id))]


@router.post("/admin/languages")
def add_language(body: LanguageIn, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    if db.scalar(select(m.Language).where(m.Language.key == body.key)):
        raise HTTPException(409, "This language key exists.")
    db.add(m.Language(**body.model_dump()))
    AuditLogManager.record(db, admin, "language_added", body.key)
    db.commit()
    return {"ok": True}


@router.put("/admin/languages/{lang_id}")
def edit_language(lang_id: int, body: LanguageIn, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    l = db.get(m.Language, lang_id)
    if not l:
        raise HTTPException(404, "Language not found.")
    for k, v in body.model_dump().items():
        setattr(l, k, v)
    AuditLogManager.record(db, admin, "language_changed", body.key)
    db.commit()
    return {"ok": True}


# ----- Audit log & statistics -----
@router.get("/admin/audit")
def audit(q: str = "", action: str = "", db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    return [{"id": a.id, "actor": a.actor_email, "action": a.action, "detail": a.detail, "created_at": iso(a.created_at)}
            for a in AuditLogManager.search(db, q, action)]


@router.get("/admin/stats")
def stats(db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    from sqlalchemy import func
    return {"per_day": StatisticsManager.submissions_per_day(db), "per_course": StatisticsManager.active_users_per_course(db),
            "totals": {"users": db.scalar(select(func.count()).select_from(m.User)),
                       "courses": db.scalar(select(func.count()).select_from(m.Course)),
                       "submissions": db.scalar(select(func.count()).select_from(m.Submission))}}


# ----- Monitoring (FR24) -----
@router.get("/admin/monitoring")
def monitoring(db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    ws = db.scalars(select(m.WorkerStatus).order_by(m.WorkerStatus.name)).all()
    alive = {n: t.is_alive() for n, (_, t) in workers.workers.items()}
    if SERVERLESS:  # the inline worker runs inside each request, so it is always available
        alive = {w.name: True for w in ws}
    recent = db.scalars(select(m.Job).order_by(m.Job.id.desc()).limit(15)).all()
    return {"workers": [{"name": w.name, "status": w.status if alive.get(w.name, False) else "down", "current_job": w.current_job,
                         "jobs_done": w.jobs_done, "restarts": w.restarts, "last_heartbeat": iso(w.last_heartbeat)} for w in ws],
            "queue_length": QueueStatsManager.length(db), "average_wait_seconds": QueueStatsManager.average_wait_seconds(db),
            "wait_alert_seconds": float(SettingsManager.get(db, "wait_alert_seconds")),
            "alerts": [{"id": a.id, "kind": a.kind, "message": a.message, "resolved": a.resolved, "created_at": iso(a.created_at)}
                       for a in db.scalars(select(m.Alert).order_by(m.Alert.id.desc()).limit(20))],
            "jobs": [{"id": j.id, "submission_id": j.submission_id, "status": j.status, "worker": j.worker, "retries": j.retries,
                      "enqueued_at": iso(j.enqueued_at), "started_at": iso(j.started_at), "finished_at": iso(j.finished_at)} for j in recent]}


@router.post("/admin/workers/{name}/crash")
def crash_worker(name: str, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    """Demo control: stops a worker so the automatic restart (24.4) and alert (24.3) can be shown."""
    if SERVERLESS:
        raise HTTPException(400, "This deployment judges inside each request (serverless), so there are no worker threads to crash. Run with Docker to demo the restart.")
    if name not in workers.workers:
        raise HTTPException(404, "Worker not found.")
    workers.crash(name)
    AuditLogManager.record(db, admin, "worker_crash_simulated", name)
    db.commit()
    return {"ok": True}


@router.post("/admin/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    a = db.get(m.Alert, alert_id)
    if a:
        a.resolved = True
        db.commit()
    return {"ok": True}


@router.get("/admin/outbox")
def outbox(db: Session = Depends(get_db), admin: m.User = Depends(admin_only)):
    return [{"id": e.id, "to": e.to, "subject": e.subject, "body": e.body, "delivered": e.delivered, "created_at": iso(e.created_at)}
            for e in db.scalars(select(m.EmailOutbox).order_by(m.EmailOutbox.id.desc()).limit(100))]
