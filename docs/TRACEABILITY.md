# Requirements → implementation

Each high-level requirement of the proposal (FR1-FR24) with the page, API and code that implement it. Paths are relative to `backend/app/` and `frontend/src/`.

| FR | Requirement | Pages | API | Code |
|---|---|---|---|---|
| FR1 | Manage Authentication (register with university e-mail, log in/out, 60-min session, reset link, lockout 5×/15 min) | Login, Register, Forgot / Reset password | `POST /api/auth/register, login, logout, forgot, reset` | `services/identity.py` AuthManager, SessionManager, PasswordResetManager, FiveFailuresLockout |
| FR2 | Manage Roles and Profiles (one role, role checks, hide other students' code and hidden tests, profile) | Profile; every route guarded by role | `GET/PUT /api/me` | `require_role`, `routers/common.py` (`test_json`, `submission_detail`) |
| FR3 | Manage Courses (create, join code / CSV, TAs, archive) | My courses, Course → tabs | `/api/courses…`, `/roster`, `/tas`, `/members` | `routers/courses.py` |
| FR4 | Administer the Platform (users, limits, audit log, statistics) | Admin: Users, Languages & limits, Audit log, Statistics | `/api/admin/users, settings, audit, stats` | `services/platform.py`, `routers/admin.py` |
| FR5 | Manage Assignments (create, draft/publish, edit + notify, deadline) | Assignment editor → Details | `/api/courses/{id}/assignments`, `/api/assignments/{id}`, `/publish` | `routers/assignments.py` |
| FR6 | Manage Test Cases (public/hidden, ZIP, limits, hidden never shown) | Assignment editor → Test cases | `/api/assignments/{id}/tests`, `/tests/zip`, `/api/tests/{id}` | `services/assessment.py` TestCaseManager, ZipTestImporter |
| FR7 | Manage Reference Solutions (upload, generate expected outputs, flag failing tests) | Assignment editor → Reference solution | `PUT /reference`, `POST /reference/generate` | ReferenceManager (sequence diagram SD 2) |
| FR8 | Manage Grading Policy (weights, late %/day, override, re-grade) | Grading policy tab, Submission (staff) | `/policy`, `/regrade`, `/api/submissions/{id}/override` | GradingPolicyManager, ILatePenalty, GradeOverrideManager |
| FR9 | Submit Code (editor / file, reject language or >100 KB, limit, history) | Assignment, My submissions | `POST /api/assignments/{id}/submissions[/file]`, `GET /api/me/submissions` | `routers/submissions.py` `accept_submission` |
| FR10 | Queue Submissions (ticket at once, FIFO, re-queue ×2, status) | Submission page (live status), Admin monitoring | `GET /api/submissions/{id}` | `services/queue.py` TicketManager, DispatchManager, FifoPolicy, RetryManager (SD 3) |
| FR11 | Execute Code in a Sandbox (isolated, limits, report exceeded limit, capture output) | Submission page (time, limit) | – | `services/sandbox.py` RunManager, LimitRule subclasses, ProcessRuntime (SD 6) |
| FR12 | Produce Verdicts (compare ignoring trailing whitespace, six verdicts, score, public details only) | Submission page | – | `services/judging.py` JudgeManager |
| FR13 | Classify Failures (signals, rules, confidence, Unclassified) | Submission → "Why did it fail?" | – | `services/feedback.py` SignalManager, TaggingManager, DetectionRule |
| FR14 | Explain Misconceptions (explanation, hint to code area, withhold unsafe hint, vote) | Submission page | `POST /api/tags/{id}/vote` | HintGuardManager (SD 4) |
| FR15 | Manage the Misconception Catalog (add/edit/disable, rules, per assignment, accuracy) | Misconception catalog, Assignment → Misconceptions | `/api/catalog`, `/api/catalog/accuracy` | CatalogManager |
| FR16 | Show the Weak-Spot Profile (counts, top 3, trend, links) | Weak spots & progress, Dashboard | `GET /api/me/weakspots` | `routers/insight.py` |
| FR17 | Normalize Code (AST, placeholders, canonical order, fingerprint) | – | – | `services/similarity.py` NormalizerManager, NormalizationStep subclasses, `fingerprint` |
| FR18 | Detect Similarity (all pairs, 0-100, ignore starter code, background) | Similarity report | `POST /similarity/run` | ComparisonManager |
| FR19 | Review Similarity Reports (threshold, side by side, flag, PDF/CSV) | Similarity report, Pair view | `GET /similarity`, `PUT /api/similarity/pairs/{id}`, `/export.csv|pdf` | ReportManager, FlagManager (SD 5) |
| FR20 | Present Analytics (heatmap, student progress, grades CSV) | Course → Class heatmap, Weak spots & progress | `/heatmap`, `/api/me/progress`, `/grades.csv` | `routers/insight.py` |
| FR21 | Manage Languages (register, per assignment, compile error, config file) | Admin → Languages & limits | `/api/languages`, `/api/admin/languages` | LanguageRegistry, `languages.json` |
| FR22 | Manage Notifications (result, 24 h reminder, announcement, preferences) | Notifications, Profile | `/api/notifications` | NotificationManager, `send_deadline_reminders` |
| FR23 | Review Submissions (TA list/filter, comment, re-review request and reply) | Submissions review, Re-review requests | `/api/assignments/{id}/submissions`, `/comments`, `/rereview`, `/api/rereviews` | `routers/submissions.py` |
| FR24 | Monitor System (workers, queue/wait, alert >60 s or worker down, auto restart) | Admin → Monitoring | `/api/admin/monitoring`, `/workers/{name}/crash` | WorkerManager.check / restart, QueueStatsManager |

## Data stores (DFD) → tables

D1 `users` · D2 `sessions` · D3 `audit_log` · D4 `test_cases` · D5 `reference_solutions` · D6 `grading_policies` · D7 `submissions` · D8 `jobs` · D9 `test_results` · D10 `misconception_categories` · D11 `tags` · D12 `fingerprints` · D13 `similarity_pairs` · D14 `worker_status`
