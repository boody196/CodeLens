"""ICourse port, assessment part: assignments (FR5), tests (FR6), reference solution (FR7),
grading policy and re-grading (FR8), categories per assignment (15.3)."""
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import SERVERLESS, get_db
from ..services.assessment import GradingPolicyManager, ReferenceManager, TestCaseManager
from ..services.identity import current_user
from ..services.notifications import NotificationManager
from ..services.platform import SettingsManager
from ..services.queue import TicketManager, send_deadline_reminders
from ..services.sandbox import LanguageRegistry
from .common import (assignment_json, assignment_member, assignment_staff, course_member, course_staff,
                     is_course_staff, iso, test_json)

router = APIRouter(prefix="/api", tags=["assignments"])


class AssignmentIn(BaseModel):
    title: str
    statement: str = ""
    language: str = "python"
    deadline: datetime
    time_limit_ms: int | None = None
    memory_mb: int | None = None
    max_submissions: int = 20
    late_allowed: bool = False
    starter_code: str = ""


class AssignmentUpdate(BaseModel):
    title: str | None = None
    statement: str | None = None
    language: str | None = None
    deadline: datetime | None = None
    time_limit_ms: int | None = None
    memory_mb: int | None = None
    max_submissions: int | None = None
    late_allowed: bool | None = None
    starter_code: str | None = None
    categories: list[str] | None = None


class TestIn(BaseModel):
    input: str = ""
    expected_output: str = ""
    hidden: bool = False
    weight: float = 1.0


class TestUpdate(BaseModel):
    input: str | None = None
    expected_output: str | None = None
    hidden: bool | None = None
    weight: float | None = None


class CodeIn(BaseModel):
    code: str


class PolicyIn(BaseModel):
    late_penalty_pct: float


def naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo:
        from datetime import timezone
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


@router.get("/courses/{course_id}/assignments")
def list_assignments(course_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = course_member(db, user, course_id)
    staff = is_course_staff(db, user, c)
    stmt = select(m.Assignment).where(m.Assignment.course_id == course_id).order_by(m.Assignment.deadline)
    if not staff:
        stmt = stmt.where(m.Assignment.status == "published")
    out = []
    for a in db.scalars(stmt):
        d = assignment_json(a, staff)
        if not staff:
            best = db.scalar(select(func.max(m.Submission.score)).where(m.Submission.assignment_id == a.id, m.Submission.student_id == user.id))
            d["my_best"] = best
            d["my_count"] = db.scalar(select(func.count()).select_from(m.Submission).where(m.Submission.assignment_id == a.id, m.Submission.student_id == user.id))
        else:
            d["submission_count"] = db.scalar(select(func.count()).select_from(m.Submission).where(m.Submission.assignment_id == a.id))
        out.append(d)
    return out


@router.get("/me/assignments")
def my_upcoming(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    if SERVERLESS:  # no monitor thread on a serverless host: check reminders when students open their list
        send_deadline_reminders(db)
    course_ids = [e.course_id for e in db.scalars(select(m.Enrollment).where(m.Enrollment.user_id == user.id, m.Enrollment.role == "student"))]
    rows = db.scalars(select(m.Assignment).where(m.Assignment.course_id.in_(course_ids or [0]), m.Assignment.status == "published")
                      .order_by(m.Assignment.deadline)).all()
    out = []
    for a in rows:
        d = assignment_json(a, False)
        d["my_best"] = db.scalar(select(func.max(m.Submission.score)).where(m.Submission.assignment_id == a.id, m.Submission.student_id == user.id))
        out.append(d)
    return out


@router.post("/courses/{course_id}/assignments")
def create_assignment(course_id: int, body: AssignmentIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = course_staff(db, user, course_id)
    if c.archived:
        raise HTTPException(400, "This course is archived and read-only.")
    if body.language not in LanguageRegistry.enabled_keys(db):
        raise HTTPException(400, "This language is not enabled.")
    a = m.Assignment(course_id=c.id, title=body.title, statement=body.statement, language=body.language,
                     deadline=naive_utc(body.deadline),
                     time_limit_ms=body.time_limit_ms or int(SettingsManager.get(db, "default_time_limit_ms")),
                     memory_mb=body.memory_mb or int(SettingsManager.get(db, "default_memory_mb")),
                     max_submissions=body.max_submissions, late_allowed=body.late_allowed,
                     starter_code=body.starter_code, status="draft")
    db.add(a)
    db.flush()
    GradingPolicyManager.get(db, a.id)
    db.commit()
    return assignment_json(a, True)


@router.get("/assignments/{assignment_id}")
def get_assignment(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_member(db, user, assignment_id)
    staff = is_course_staff(db, user, a.course)
    d = assignment_json(a, staff)
    d["is_staff"] = staff
    d["tests"] = [test_json(t, staff) for t in TestCaseManager.list(db, a.id)]
    d["late_penalty_pct"] = GradingPolicyManager.get(db, a.id).late_penalty_pct
    if staff:
        ref = ReferenceManager.get(db, a.id)
        d["reference_code"] = ref.code if ref else ""
    else:
        d["my_count"] = db.scalar(select(func.count()).select_from(m.Submission).where(m.Submission.assignment_id == a.id, m.Submission.student_id == user.id))
    db.commit()
    return d


@router.put("/assignments/{assignment_id}")
def update_assignment(assignment_id: int, body: AssignmentUpdate, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    data = body.model_dump(exclude_none=True)
    if "deadline" in data:
        data["deadline"] = naive_utc(data["deadline"])
        a.reminder_sent = False
    changed_public = a.status == "published" and ("statement" in data and data["statement"] != a.statement
                                                   or "deadline" in data and data["deadline"] != a.deadline)
    for k, v in data.items():
        setattr(a, k, v)
    if changed_public:  # 5.3
        for e in db.scalars(select(m.Enrollment).where(m.Enrollment.course_id == a.course_id, m.Enrollment.role == "student")):
            NotificationManager.notify(db, e.user, "announcement",
                                       f"\"{a.title}\" was updated. Deadline: {a.deadline:%Y-%m-%d %H:%M} UTC.", f"/assignments/{a.id}")
    db.commit()
    return assignment_json(a, True)


@router.post("/assignments/{assignment_id}/publish")
def publish(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    if not TestCaseManager.list(db, a.id):
        raise HTTPException(400, "Add at least one test case before publishing.")
    a.status = "published"
    for e in db.scalars(select(m.Enrollment).where(m.Enrollment.course_id == a.course_id, m.Enrollment.role == "student")):
        NotificationManager.notify(db, e.user, "announcement", f"New assignment: \"{a.title}\", due {a.deadline:%Y-%m-%d %H:%M} UTC.", f"/assignments/{a.id}")
    db.commit()
    return assignment_json(a, True)


@router.post("/assignments/{assignment_id}/unpublish")
def unpublish(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    a.status = "draft"
    db.commit()
    return assignment_json(a, True)


@router.delete("/assignments/{assignment_id}")
def delete_assignment(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    db.delete(a)
    db.commit()
    return {"ok": True}


# ----- Test cases (FR6) -----
@router.post("/assignments/{assignment_id}/tests")
def add_test(assignment_id: int, body: TestIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    t = TestCaseManager.add(db, a.id, body.input, body.expected_output, body.hidden, body.weight)
    db.commit()
    return test_json(t, True)


@router.post("/assignments/{assignment_id}/tests/zip")
async def upload_tests_zip(assignment_id: int, file: UploadFile = File(...), hidden: bool = Form(False),
                           db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    n = TestCaseManager.import_zip(db, a.id, await file.read(), hidden)
    return {"added": n}


@router.put("/tests/{test_id}")
def update_test(test_id: int, body: TestUpdate, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    t = db.get(m.TestCase, test_id)
    if not t:
        raise HTTPException(404, "Test not found.")
    assignment_staff(db, user, t.assignment_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(t, k, v)
    db.commit()
    return test_json(t, True)


@router.delete("/tests/{test_id}")
def delete_test(test_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    t = db.get(m.TestCase, test_id)
    if not t:
        raise HTTPException(404, "Test not found.")
    assignment_staff(db, user, t.assignment_id)
    db.delete(t)
    db.commit()
    return {"ok": True}


# ----- Reference solution (FR7) -----
@router.put("/assignments/{assignment_id}/reference")
def upload_reference(assignment_id: int, body: CodeIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    ReferenceManager.upload(db, a, body.code)
    return {"ok": True}


@router.post("/assignments/{assignment_id}/reference/generate")
def generate_expected(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    return ReferenceManager.generate_expected(db, a)


# ----- Grading policy (FR8) -----
@router.put("/assignments/{assignment_id}/policy")
def set_policy(assignment_id: int, body: PolicyIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    if not 0 <= body.late_penalty_pct <= 100:
        raise HTTPException(400, "Penalty must be between 0 and 100 percent per day.")
    GradingPolicyManager.get(db, a.id).late_penalty_pct = body.late_penalty_pct
    db.commit()
    return {"ok": True}


@router.post("/assignments/{assignment_id}/regrade")
def regrade(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Re-grade all submissions after the tests change (8.4)."""
    a = assignment_staff(db, user, assignment_id)
    subs = db.scalars(select(m.Submission).where(m.Submission.assignment_id == a.id, m.Submission.status.in_(["done", "failed"]))).all()
    for s in subs:
        s.status = "queued"
        TicketManager.enqueue(db, s)
    return {"queued": len(subs)}
