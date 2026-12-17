# M1 Mohamed Wael - Product Owner + Developer

**Requirements:** FR1-FR4  
**Services:** SS1 Identity Management, SS2 Course Management, SS12 Platform Administration

## Files I own

- `backend/app/services/identity.py`
- `backend/app/services/platform.py`
- `backend/app/routers/auth.py`
- `backend/app/routers/courses.py`
- `backend/app/routers/admin.py (users, settings, audit, stats)`
- `frontend/src/pages/Auth.jsx`
- `frontend/src/pages/Admin.jsx (Users, Audit, Stats)`

## Diagram -> code

- Level 2 component diagram: each "... manager" is a class with the same name in the files above.
- Level 3 class diagram: interfaces are abstract classes (ABC); managers hold them as attributes, never concrete classes.
- Sequence diagram: Log in (SD 1): unknown e-mail, locked account, wrong password, audit record.

## What I show in the demo video

- Log in with a wrong password 5 times and show the lock message.
- Change a user's role as admin and show it in the audit log.

## My work log

<!-- Mohamed Wael: add a line here for each change you push to this branch. -->
