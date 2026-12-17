# CodeLens

**An automated programming judge that tells students *why* their code failed, and tells instructors *who copied from whom*.**

CSE251 Software Engineering project, Alamein International University, Fall 2026. This repository is the full implementation of the design in our PM1 and PM2 reports (use cases, architecture Level 0-3, class diagrams after SOLID, DFDs and sequence diagrams).

- **Live website:** https://codelensswds.vercel.app/
- **Demo video:** _add the video link here_
- **Clickable UI prototype:** https://claude.ai/artifact/M4vdArrtD42rxUWYDBDt1s (share it with view access before submitting)

## Team

| Tag | ID | Name | Scrum role | Owns (FRs) | Branch |
|---|---|---|---|---|---|
| M1 | 24100444 | Mohamed Wael | Product Owner + Developer | FR1-FR4: accounts, roles, courses, administration (SS1, SS2, SS12) | `m1-mohamed-wael` |
| M2 | 24100571 | Doha Mahmoud | Scrum Master + Developer | FR5-FR8: assignments, tests, reference solutions, grading policy (SS3) | `m2-doha-mahmoud` |
| M3 | 24100417 | Abdelrahman Ahmed | Developer | FR9-FR12: submission, queue, sandbox, verdict (SS4, SS5, SS7) | `m3-abdelrahman-ahmed` |
| M4 | 24100570 | Shaimaa Mohammed | Developer | FR13-FR16: misconception tagging and weak-spot profile (SS8) | `m4-shaimaa-mohammed` |
| M5 | 24100546 | Rohima Ahmed | Developer | FR17-FR20: similarity detection and analytics (SS9, SS10) | `m5-rohima-ahmed` |
| M6 | 24100507 | Eyad Hatem | Developer | FR21-FR24: languages, notifications, review, monitoring (SS6, SS11) | `m6-eyad-hatem` |

## What it does

Three user types, each with its own pages:

| Student | Instructor / TA | Admin |
|---|---|---|
| Register / log in / reset password | Create courses, join code, CSV roster, add TAs, archive | Create, deactivate, delete users and change roles |
| Join a course, see deadlines and announcements | Create, publish and edit assignments (Python or C++) | Register languages, default time / memory limits |
| Submit code (editor or file upload) | Public and hidden tests, ZIP upload, weights | Searchable audit log (logins, role changes, grade overrides) |
| Live status: queued → running → done | Reference solution → expected outputs, suspect tests flagged | Statistics: submissions per day, active users per course |
| Per-test verdicts (details for public tests only) | Late penalty, re-grade all, grade override with comment | Monitoring: workers, queue length, average wait, alerts, automatic worker restart |
| **"Why did it fail?"** misconception tags, explanation and a guiding hint | Class **heatmap** of misconceptions × assignments, grades CSV | E-mail outbox (every mail sent by the platform) |
| Rate each hint helpful / not helpful | **Similarity**: AST-normalized comparison, ranked pairs, side-by-side view, flag, CSV/PDF export | |
| **Weak-spot profile**: top 3, trend per week, links to submissions | TA review: filter submissions, comment, label, answer re-review requests | |
| Request a re-review, notifications and preferences | Misconception catalog: add / edit / disable categories, thresholds, accuracy vs TA labels | |

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19 + Vite + React Router (single-page app, plain CSS) |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2 |
| Database | PostgreSQL (SQLite works for quick local runs) |
| Sandbox | Separate process per run with CPU / memory / process / output limits (`setrlimit`), its own network namespace, runs as the unprivileged `nobody` user in a fresh temporary folder; Python 3 and g++ (C++17) |
| Deployment | Vercel (FastAPI function + React on the CDN) with a Neon PostgreSQL database; a Docker image and Render blueprint are also included |

## How the code follows our diagrams

Each PM2 service is one module, and each "... manager" component of the Level 2 / Level 3 diagrams is a class with the same name. Interfaces drawn as balls and sockets are abstract classes (e.g. `IContainerRuntime`, `ILatePenalty`, `IQueuePolicy`, `IMailGateway`), so concrete classes never depend on each other (Dependency Inversion).

| Service (PM2) | Code | Main classes |
|---|---|---|
| SS1 Identity Management | `backend/app/services/identity.py`, `routers/auth.py` | `AuthManager`, `SessionManager` (60-min timeout), `PasswordResetManager`, `AccountManager`, `FiveFailuresLockout` (`ILockoutPolicy`), `BCryptHasher` (`IPasswordHasher`) |
| SS2 Course Management | `routers/courses.py` | courses, enrolment by join code or CSV, TAs, announcements |
| SS3 Assessment Management | `services/assessment.py`, `routers/assignments.py` | `TestCaseManager`, `ReferenceManager`, `GradingPolicyManager`, `GradeOverrideManager`, `PercentPerDayPenalty` / `NoLatePenalty` (`ILatePenalty`), `ZipTestImporter` (`ITestImporter`) |
| SS4 Submission Management | `routers/submissions.py` | validation (size, language, limit, deadline), history, TA review, re-review |
| SS5 Queue Management | `services/queue.py` | `TicketManager`, `DispatchManager`, `RetryManager` (re-queue up to 2 times), `QueueStatsManager`, `FifoPolicy` (`IQueuePolicy`) |
| SS6 Sandbox Execution | `services/sandbox.py`, `app/languages.json` | `RunManager`, `ContainerManager`, `LimitManager` with `LimitRule` subclasses, `LanguageRegistry`, `ProcessRuntime` (`IContainerRuntime`), `WorkerManager` |
| SS7 Judging Engine | `services/judging.py` | `JudgeManager`: verdicts, weighted score |
| SS8 Feedback Engine | `services/feedback.py` | `SignalManager`, `TaggingManager`, `HintGuardManager`, `CatalogManager`, 13 `DetectionRule` subclasses |
| SS9 Analytics | `routers/insight.py` | weak spots, progress, heatmap, grades CSV |
| SS10 Similarity Engine | `services/similarity.py` | `ParserManager`, `NormalizerManager` with `NormalizationStep` subclasses, `ComparisonManager`, `ReportManager`, `FlagManager` |
| SS11 Notification Management | `services/notifications.py` | `NotificationManager`, `OutboxMailGateway` (`IMailGateway`) |
| SS12 Platform Administration | `services/platform.py`, `routers/admin.py` | `AuditLogManager`, `SettingsManager`, `StatisticsManager`, monitoring |

The database tables carry the data-store IDs of our DFDs (D1 Users ... D14 Worker status) in `backend/app/models.py`. A full requirement-by-requirement map is in [`docs/TRACEABILITY.md`](docs/TRACEABILITY.md).

## How to run

### Option 1: Docker (recommended)

```bash
docker compose up --build
```

Open http://localhost:8000. This starts PostgreSQL and the app; the first start fills the database with demo data.

### Option 2: Without Docker

Requirements: Python 3.11+, Node 20+, and `g++` for C++ assignments. PostgreSQL is optional (SQLite is used if `DATABASE_URL` is not set).

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DATABASE_URL=postgresql://codelens:codelens@localhost/codelens   # optional
uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev            # http://localhost:5173, API calls are proxied to :8000
```

API documentation (Swagger) is at http://localhost:8000/docs.

### Demo accounts

All demo accounts use the password **`CodeLens123`**.

| Role | E-mail |
|---|---|
| Student | `sara.student@aiu.edu.eg` (also `omar`, `laila`, `youssef`, `mariam` `.student@aiu.edu.eg`) |
| Instructor | `dr.hassan@aiu.edu.eg` |
| TA | `ta.nour@aiu.edu.eg` |
| Admin | `admin@aiu.edu.eg` |

The demo course **CSE111 Programming 1** (join code `CSE111`) has three published assignments with public and hidden tests and 13 judged submissions showing different misconceptions, plus a renamed copy that the similarity check finds.

### Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./codelens.db` | PostgreSQL connection string |
| `SEED_DEMO` | `true` | Fill an empty database with demo data |
| `START_WORKERS` | `true` | Start the sandbox workers inside the web process |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | unset | Send e-mail for real; without them mails are only stored in the outbox |

## Tests

With the server running:

```bash
cd backend && python tests/smoke_test.py http://localhost:8000
```

It logs in as every role and checks submitting and judging, hidden-test protection, access control, similarity (a renamed copy scores above 90), grade override in the audit log, re-review, analytics, worker crash and automatic restart, and account lockout after 5 failed logins.

## Deployment

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). In short: on Vercel choose **Add New → Project**, import this repository, add a Neon Postgres database from the **Storage** tab (it sets `DATABASE_URL`), and deploy. `index.py` is the entrypoint, `public/` holds the built frontend (rebuild it with `scripts/build_frontend.sh`).

On Vercel there are no long-running worker threads, so each submission is judged inside its own request, and C++ cannot be compiled there (Python assignments work fully). The Docker image (`docker compose up`, or Render with `render.yaml`) runs the full design: background sandbox workers, automatic worker restart and C++ judging.

## Known limits

- The PM2 design runs each submission in a Docker container. Free hosting does not allow starting containers, so the deployed version uses a process sandbox (`ProcessRuntime`). Because `RunManager` only depends on `IContainerRuntime`, a `DockerRuntime` can be added without changing other code.
- The workers run as threads inside the web process, so the deployed site uses a single instance.
- On Render's free plan the site sleeps after 15 minutes without visits; the first request after that takes about a minute.
