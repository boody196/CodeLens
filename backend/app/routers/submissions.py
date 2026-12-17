"""ISubmission port: submit code (FR9), follow a submission (10.4, 12.4), TA review and re-review (FR23),
grade override (8.3)."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..services.assessment import GradeOverrideManager
from ..services.identity import current_user, student_only
from ..services.notifications import NotificationManager
from ..services.platform import SettingsManager
from ..services.queue import TicketManager
from ..services.sandbox import LanguageRegistry
from .common import (assignment_member, assignment_staff, is_course_staff, iso, submission_detail,
                     submission_summary)

router = APIRouter(prefix="/api", tags=["submissions"])

EXT = {".py": "python", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp"}


class SubmitIn(BaseModel):
    code: str
    language: str | None = None


class CommentIn(BaseModel):
    body: str


class OverrideIn(BaseModel):
    score: float | None
    comment: str = ""


class LabelIn(BaseModel):
    label: str


class ReReviewIn(BaseModel):
    reason: str


class ReReviewReply(BaseModel):
    status: str  # accepted | rejected
    reply: str
    new_score: float | None = None


def accept_submission(db: Session, user: m.User, a: m.Assignment, code: str, language: str) -> m.Submission:
    """SubmissionManager: validate (9.2, 9.3, 5.4), store, queue (10.1)."""
    if a.course.archived:
        raise HTTPException(400, "This course is archived and read-only.")
    if language not in LanguageRegistry.enabled_keys(db):
        raise HTTPException(400, f"Language '{language}' is not supported.")
    if language != a.language:
        raise HTTPException(400, f"This assignment must be solved in {a.language}.")
    max_kb = int(SettingsManager.get(db, "max_code_kb") or 100)
    if len(code.encode()) > max_kb * 1024:
        raise HTTPException(400, f"The code is larger than {max_kb} KB.")
    if not code.strip():
        raise HTTPException(400, "The code is empty.")
    if a.deadline < m.now() and not a.late_allowed:
        raise HTTPException(400, "The deadline has passed and late submissions are not allowed.")
    used = db.scalar(select(func.count()).select_from(m.Submission).where(m.Submission.assignment_id == a.id, m.Submission.student_id == user.id))
    if used >= a.max_submissions:
        raise HTTPException(400, f"You have used all {a.max_submissions} submissions for this assignment.")
    sub = m.Submission(assignment_id=a.id, student_id=user.id, code=code, language=language, status="queued")
    db.add(sub)
    db.flush()
    TicketManager.enqueue(db, sub)
    return sub


@router.post("/assignments/{assignment_id}/submissions")
def submit(assignment_id: int, body: SubmitIn, db: Session = Depends(get_db), user: m.User = Depends(student_only)):
    a = assignment_member(db, user, assignment_id)
    sub = accept_submission(db, user, a, body.code, body.language or a.language)
    return {"ticket": sub.id, "status": sub.status}


@router.post("/assignments/{assignment_id}/submissions/file")
async def submit_file(assignment_id: int, file: UploadFile = File(...), db: Session = Depends(get_db), user: m.User = Depends(student_only)):
    a = assignment_member(db, user, assignment_id)
    name = (file.filename or "").lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in EXT:
        raise HTTPException(400, "Unsupported file type. Upload a .py or .cpp file.")
    data = await file.read()
    sub = accept_submission(db, user, a, data.decode(errors="replace"), EXT[ext])
    return {"ticket": sub.id, "status": sub.status}


@router.get("/me/submissions")
def my_submissions(assignment_id: int | None = None, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    stmt = select(m.Submission).where(m.Submission.student_id == user.id).order_by(m.Submission.id.desc())
    if assignment_id:
        stmt = stmt.where(m.Submission.assignment_id == assignment_id)
    return [submission_summary(s) for s in db.scalars(stmt.limit(300))]


@router.get("/submissions/{submission_id}")
def get_submission(submission_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = db.get(m.Submission, submission_id)
    if not s:
        raise HTTPException(404, "Submission not found.")
    staff = is_course_staff(db, user, s.assignment.course)
    if not staff and s.student_id != user.id:  # 2.3: never another student's code
        raise HTTPException(404, "Submission not found.")
    d = submission_detail(db, s, staff)
    d["is_staff"] = staff
    d["course_id"] = s.assignment.course_id
    return d


@router.get("/assignments/{assignment_id}/submissions")
def assignment_submissions(assignment_id: int, verdict: str = "", student: str = "", only_final: bool = False,
                           db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """TA list and filter (23.1)."""
    a = assignment_staff(db, user, assignment_id)
    stmt = select(m.Submission).where(m.Submission.assignment_id == a.id).order_by(m.Submission.id.desc())
    if verdict:
        stmt = stmt.where(m.Submission.verdict == verdict)
    if student:
        stmt = stmt.join(m.User, m.User.id == m.Submission.student_id).where(
            (m.User.email.ilike(f"%{student}%")) | (m.User.name.ilike(f"%{student}%")))
    subs = db.scalars(stmt).all()
    if only_final:
        seen, final = set(), []
        for s in subs:
            if s.student_id not in seen:
                seen.add(s.student_id)
                final.append(s)
        subs = final
    return [submission_summary(s) for s in subs]


@router.post("/submissions/{submission_id}/comments")
def add_comment(submission_id: int, body: CommentIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = db.get(m.Submission, submission_id)
    if not s:
        raise HTTPException(404, "Submission not found.")
    if not is_course_staff(db, user, s.assignment.course):
        raise HTTPException(403, "Only course staff can comment.")
    db.add(m.Comment(submission_id=s.id, author_id=user.id, body=body.body.strip()))
    NotificationManager.notify(db, s.student, "review", f"{user.name} commented on your submission #{s.id}.", f"/submissions/{s.id}", force=True)
    db.commit()
    return {"ok": True}


@router.post("/submissions/{submission_id}/override")
def override(submission_id: int, body: OverrideIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = db.get(m.Submission, submission_id)
    if not s or not is_course_staff(db, user, s.assignment.course):
        raise HTTPException(404, "Submission not found.")
    GradeOverrideManager.override(db, user, s, body.score, body.comment)
    return {"ok": True}


@router.put("/submissions/{submission_id}/label")
def ta_label(submission_id: int, body: LabelIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = db.get(m.Submission, submission_id)
    if not s or not is_course_staff(db, user, s.assignment.course):
        raise HTTPException(404, "Submission not found.")
    s.ta_label = body.label
    db.commit()
    return {"ok": True}


@router.post("/submissions/{submission_id}/rereview")
def request_rereview(submission_id: int, body: ReReviewIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    s = db.get(m.Submission, submission_id)
    if not s or s.student_id != user.id:
        raise HTTPException(404, "Submission not found.")
    if not body.reason.strip():
        raise HTTPException(400, "Please explain why you ask for a re-review.")
    if db.scalar(select(m.ReReviewRequest).where(m.ReReviewRequest.submission_id == s.id, m.ReReviewRequest.status == "open")):
        raise HTTPException(400, "There is already an open request for this submission.")
    db.add(m.ReReviewRequest(submission_id=s.id, student_id=user.id, reason=body.reason.strip()))
    c = s.assignment.course
    staff_ids = {c.owner_id} | {e.user_id for e in db.scalars(select(m.Enrollment).where(m.Enrollment.course_id == c.id, m.Enrollment.role == "ta"))}
    for uid in staff_ids:
        NotificationManager.notify(db, db.get(m.User, uid), "review", f"{user.name} asked for a re-review of submission #{s.id}.", "/staff/rereviews", force=True)
    db.commit()
    return {"ok": True}


@router.get("/rereviews")
def list_rereviews(status: str = "", db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    rows = db.scalars(select(m.ReReviewRequest).order_by(m.ReReviewRequest.id.desc())).all()
    out = []
    for r in rows:
        if status and r.status != status:
            continue
        if not is_course_staff(db, user, r.submission.assignment.course):
            continue
        out.append({"id": r.id, "submission_id": r.submission_id, "assignment": r.submission.assignment.title,
                    "student": r.student.name, "email": r.student.email, "reason": r.reason, "status": r.status,
                    "reply": r.reply, "score": r.submission.final_score, "created_at": iso(r.created_at)})
    return out


@router.put("/rereviews/{request_id}")
def answer_rereview(request_id: int, body: ReReviewReply, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """TA accepts or rejects with a reply (23.4); accepting may change the grade through the override manager."""
    r = db.get(m.ReReviewRequest, request_id)
    if not r or not is_course_staff(db, user, r.submission.assignment.course):
        raise HTTPException(404, "Request not found.")
    if body.status not in ("accepted", "rejected"):
        raise HTTPException(400, "Status must be accepted or rejected.")
    if not body.reply.strip():
        raise HTTPException(400, "Please write a reply.")
    r.status, r.reply = body.status, body.reply.strip()
    if body.status == "accepted" and body.new_score is not None:
        GradeOverrideManager.override(db, user, r.submission, body.new_score, f"Re-review: {body.reply.strip()}")
    NotificationManager.notify(db, r.student, "review", f"Your re-review request for submission #{r.submission_id} was {body.status}.",
                               f"/submissions/{r.submission_id}", force=True)
    db.commit()
    return {"ok": True}
