# M6 Eyad Hatem - Developer

**Requirements:** FR21-FR24  
**Services:** SS6 Sandbox Execution, SS11 Notification Management

## Files I own

- `backend/app/services/sandbox.py`
- `backend/app/languages.json`
- `backend/app/services/notifications.py`
- `backend/app/services/queue.py (WorkerManager, monitoring)`
- `frontend/src/pages/Admin.jsx (Monitoring, Settings, Outbox)`

## Diagram -> code

- Level 2 component diagram: each "... manager" is a class with the same name in the files above.
- Level 3 class diagram: interfaces are abstract classes (ABC); managers hold them as attributes, never concrete classes.
- Sequence diagram: Execute code in a sandbox (SD 6): compile C++ once, run every test, the box is always removed.

## What I show in the demo video

- Submit a C++ solution with a compile error and show the compiler message.
- Simulate a worker crash on the Monitoring page and show the automatic restart.

## My work log

<!-- Eyad Hatem: add a line here for each change you push to this branch. -->
