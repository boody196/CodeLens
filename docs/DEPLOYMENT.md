# Deploying CodeLens for free

The app is one Docker image (React frontend built into the FastAPI backend) plus a PostgreSQL database.

## Render (recommended, about 10 minutes)

1. Make sure the GitHub repository is **public** (Settings → General → Danger Zone → Change visibility).
2. Sign in to https://render.com with GitHub.
3. Click **New → Blueprint**, choose the `codelens` repository and click **Apply**.
   `render.yaml` creates:
   - `codelens` – a free Docker web service (health check `/api/health`)
   - `codelens-db` – a free PostgreSQL database, connected through `DATABASE_URL`
4. Wait for the first build (5-8 minutes). Your site is at `https://codelens-XXXX.onrender.com`.
5. Open it and log in with a demo account (password `CodeLens123`). Put the URL in the README.

Notes about the free plan:
- The web service sleeps after 15 minutes without traffic; the first visit afterwards takes about a minute. **Open the site a few minutes before recording or presenting.**
- Free Render PostgreSQL databases expire after 30 days. If that is too short, use Neon (below) for the database.

## Database on Neon instead (does not expire)

1. Create a free project at https://neon.tech and copy the connection string (`postgresql://...`).
2. In Render, open the `codelens` service → **Environment** and set `DATABASE_URL` to the Neon string (remove the link to `codelens-db`).
3. Click **Manual Deploy → Deploy latest commit**. Tables and demo data are created on first start.

## Showing the database live (for the demo video)

- Render: database page → **Connect** → copy the PSQL command, run it in a terminal.
- Neon: the **SQL Editor** in the browser.

Useful queries:

```sql
SELECT id, student_id, status, verdict, score, created_at FROM submissions ORDER BY id DESC LIMIT 5;
SELECT submission_id, category_key, confidence FROM tags ORDER BY id DESC LIMIT 5;
SELECT id, status, worker, retries FROM jobs ORDER BY id DESC LIMIT 5;
SELECT actor_email, action, detail, created_at FROM audit_log ORDER BY id DESC LIMIT 5;
SELECT id, email, role, active FROM users ORDER BY id DESC LIMIT 5;
```

## Real e-mail (optional)

Without SMTP settings, every e-mail is stored and shown on the Admin → E-mail outbox page, which is enough for the demo. To send real mail, add `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM` (for example a Gmail app password) to the service environment.
