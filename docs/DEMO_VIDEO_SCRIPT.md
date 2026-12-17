# Demo video script (about 15-18 minutes)

The grading asks for four things: every page and feature working, the backend code explained, a database change shown live, and a login as every user type. Split the parts between team members so everyone appears. Before recording, open the deployed site once (it sleeps on the free plan) and open the database console in a second window.

| Part | Who | Time |
|---|---|---|
| 1. Intro and architecture | M1 Mohamed | 1:30 |
| 2. Student pages | M3 Abdelrahman + M4 Shaimaa | 4:00 |
| 3. Instructor / TA pages | M2 Doha + M5 Rohima | 5:00 |
| 4. Admin pages | M1 Mohamed + M6 Eyad | 3:00 |
| 5. Backend code walk-through | each member, own service | 4:00 |
| 6. Live database change | M3 Abdelrahman | 1:00 (can be done inside part 2) |

## 1. Intro (M1)
- "CodeLens is an automated judge that explains why code fails and finds copied submissions."
- Show the README: team table, tech stack (React, FastAPI, PostgreSQL, Docker on Render), and the table that maps each PM2 service to a code file.
- Show the GitHub repository: `main` plus one branch per member.

## 2. Student (M3, M4)
1. **Register** page (university e-mail check), then **log in** as `sara.student@aiu.edu.eg`.
2. **Dashboard**: courses, upcoming deadlines, latest submissions, top weak spots. Join a course with a code (create a second course first as the instructor if you want to show it).
3. **Course** page: assignments and announcements.
4. **Assignment "Sum of a list"**: statement, public tests, note that hidden tests are not shown. Paste a wrong solution (for example the loop `for i in range(1, n)`), click **Submit**.
5. **Submission** page: status changes queued → running → done. Show per-test verdicts, hidden tests without details, the **"Why did it fail?"** card (Off-by-one, confidence, hint pointing to the line), vote *helpful*.
6. **Live database (part 6)**: switch to the database console and run
   `SELECT id, status, verdict, score FROM submissions ORDER BY id DESC LIMIT 3;`
   and `SELECT * FROM tags ORDER BY id DESC LIMIT 3;` to show the new row that was just written.
7. Fix the code, submit again, show **Accepted**.
8. **My submissions** with filter, **Weak spots & progress** (top 3, trend, links), **Request re-review** on a submission, **Notifications**, **Profile** (change name, notification preferences).
9. Log out. Show that opening `/admin` as a student redirects back (access control).

## 3. Instructor / TA (M2, M5)
Log in as `dr.hassan@aiu.edu.eg`.
1. **My courses**: create a course, see the join code.
2. **Course → Students & TAs**: upload a CSV roster (`email,name`), add `ta.nour@aiu.edu.eg` as TA.
3. **Announcements**: post one (students get a notification).
4. **New assignment** → **Assignment editor**: details, deadline, limits, late penalty switch.
   - **Test cases**: add a public and a hidden test, change a weight, upload a ZIP (`1.in`, `1.out`, ...).
   - **Reference solution**: paste a solution, **Save & generate expected outputs**; a test where it crashes is flagged *suspect*.
   - **Grading policy**: late penalty, **Re-grade all**, **Export grades CSV**.
   - **Misconceptions**: pick categories for this assignment. **Publish**.
5. **Submissions** of "Sum of a list": filter by verdict, open one, add a **comment**, **override** the grade with a reason, set a **TA label**.
6. **Re-review requests**: answer Sara's request (accept with a new score).
7. **Class heatmap** tab: which misconception hits which assignment.
8. **Similarity** of "Count primes": **Run comparison**, show the ranked pairs, open the 100% pair (renamed variables, same structure), explain the highlighted lines, try **Escalate** without a note (refused), add a note and escalate. **Export PDF**.
9. **Misconception catalog**: edit a category's hint and threshold, see helpful percentages and agreement with TA labels.
10. Log in as `ta.nour@aiu.edu.eg` briefly to show the TA sees the same course tools.

## 4. Admin (M1, M6)
Log in as `admin@aiu.edu.eg`.
1. **Users**: create an instructor, change a role, deactivate and activate a user.
2. **Languages & limits**: show Python and C++ with their compile/run commands, register a new language entry, change default limits.
3. **Monitoring**: two workers, queue length, average wait. Click **Simulate crash** on worker-1: within a few seconds an alert appears and the worker is restarted automatically (restart count goes up).
4. **Audit log**: filter by `grade_override` and `role_changed` to show what you did earlier.
5. **Statistics**: submissions per day, active users per course.
6. **E-mail outbox**: the password-reset link and roster invitations.

## 5. Backend code (each member, about 40 s each, in VS Code or on GitHub)
- **M1** `services/identity.py`: `AuthManager.login` (unknown e-mail, lockout after 5 failures, wrong password, audit record), `SessionManager` 60-minute timeout, `require_role` dependencies.
- **M2** `services/assessment.py`: `ReferenceManager.generate_expected` (loop over tests, store or flag suspect), `ILatePenalty` classes, `GradeOverrideManager` writes the audit log.
- **M3** `services/queue.py` + `routers/submissions.py`: `accept_submission` checks, `TicketManager.enqueue` stores the job before returning the ticket, `DispatchManager` FIFO, `RetryManager` (2 retries), `judge_submission`.
- **M4** `services/feedback.py`: `SignalManager`, the `DetectionRule` subclasses (show `OffByOneRule`), threshold and "Unclassified", `HintGuardManager`.
- **M5** `services/similarity.py`: AST normalization steps (rename identifiers, literals to types, canonical order), winnowed fingerprints, Jaccard score, starter code removed; analytics heatmap in `routers/insight.py`.
- **M6** `services/sandbox.py`: `RunManager.run` (compile once for C++, run each test, always remove the box), `LimitRule` classes (CPU, memory, processes, output, network, unprivileged user), `languages.json`; monitoring and auto-restart in `WorkerManager.check`.
- Mention that every route is listed at `/docs` (Swagger).
