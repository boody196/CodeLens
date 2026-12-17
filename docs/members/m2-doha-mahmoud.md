# M2 Doha Mahmoud - Scrum Master + Developer

**Requirements:** FR5-FR8  
**Services:** SS3 Assessment Management

## Files I own

- `backend/app/services/assessment.py`
- `backend/app/routers/assignments.py`
- `frontend/src/pages/Staff.jsx (AssignmentEditor, TestsTab, ReferenceTab, GradingTab)`

## Diagram -> code

- Level 2 component diagram: each "... manager" is a class with the same name in the files above.
- Level 3 class diagram: interfaces are abstract classes (ABC); managers hold them as attributes, never concrete classes.
- Sequence diagram: Generate expected outputs (SD 2): loop over tests through the sandbox, store the output or flag the test as suspect.

## What I show in the demo video

- Create an assignment, add tests, upload a reference solution and generate expected outputs.
- Override a grade and show the audit log entry.

## My work log

<!-- Doha Mahmoud: add a line here for each change you push to this branch. -->
