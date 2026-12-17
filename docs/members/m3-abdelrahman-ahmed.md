# M3 Abdelrahman Ahmed - Developer

**Requirements:** FR9-FR12  
**Services:** SS4 Submission Management, SS5 Queue Management, SS7 Judging Engine

## Files I own

- `backend/app/services/queue.py`
- `backend/app/services/judging.py`
- `backend/app/routers/submissions.py`
- `frontend/src/pages/Student.jsx (AssignmentPage, MySubmissions)`
- `frontend/src/pages/Shared.jsx (SubmissionPage)`

## Diagram -> code

- Level 2 component diagram: each "... manager" is a class with the same name in the files above.
- Level 3 class diagram: interfaces are abstract classes (ABC); managers hold them as attributes, never concrete classes.
- Sequence diagram: Queue submissions (SD 3): enqueue() stores the job before the ticket is returned; wake() is asynchronous; RetryManager re-queues up to 2 times.

## What I show in the demo video

- Submit code and show queued -> running -> done.
- Show the new row in the submissions and jobs tables in the database.

## My work log

<!-- Abdelrahman Ahmed: add a line here for each change you push to this branch. -->
