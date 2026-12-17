# Deployment

## Vercel + Neon (the live site)

1. Sign in at <https://vercel.com> with GitHub.
2. **Add New → Project**, import `boody196/codelens`. Leave every setting as it is (framework: FastAPI/Other, no build command). Click **Deploy**. The first deploy will fail or show errors because there is no database yet; that is expected.
3. In the project open **Storage → Create Database → Neon (Serverless Postgres)**, accept the free plan, and connect it to the project for all environments. This adds `DATABASE_URL` (and `POSTGRES_URL`).
4. **Deployments → ⋯ → Redeploy**.
5. Open the URL. The first visit takes about 20-40 seconds because the app creates the tables and the demo data. Sign in with `sara.student@aiu.edu.eg` / `CodeLens123`.

How it is wired:
- `index.py` (repo root) imports the FastAPI app from `backend/app`. `vercel.json` gives it 60 seconds per request.
- `public/` is the built React app, served by Vercel's CDN. Rebuild after frontend changes with `scripts/build_frontend.sh` and commit `public/` and `backend/app/spa_index.html`.
- `VERCEL` is set by Vercel, which switches CodeLens to inline judging: the submission is judged during the submit request, and similarity runs finish during their request. Deadline reminders are checked when students open their assignment list.

Limits on Vercel: C++ assignments cannot compile (no g++ in the runtime; students get a clear error), the "crash worker" demo button is disabled, and the network/uid sandbox layers apply only where the process is root (Docker).

## Docker (full design)

`docker compose up --build`, then open <http://localhost:8000>. This runs the background workers, the monitor that restarts crashed workers, and C++ judging.

## Render (alternative)

**New → Blueprint**, pick this repository; `render.yaml` creates the web service and the PostgreSQL database.
