"""Shared access checks (AccessManager rules, 2.2/2.3) and JSON serializers."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m


def iso(dt):
    return dt.isoformat() + "Z" if dt else None


def is_course_staff(db: Session, user: m.User, course: m.Course) -> bool:
    if user.role == "admin" or course.owner_id == user.id:
        return True
    e = db.scalar(select(m.Enrollment).where(m.Enrollment.course_id == course.id, m.Enrollment.user_id == user.id))
    return bool(e and e.role == "ta")


def is_enrolled(db: Session, user: m.User, course: m.Course) -> bool:
    return bool(db.scalar(select(m.Enrollment).where(m.Enrollment.course_id == course.id, m.Enrollment.user_id == user.id)))


def get_course(db: Session, course_id: int) -> m.Course:
    c = db.get(m.Course, course_id)
    if not c:
        raise HTTPException(404, "Course not found.")
    return c


def course_staff(db: Session, user: m.User, course_id: int) -> m.Course:
    c = get_course(db, course_id)
    if not is_course_staff(db, user, c):
        raise HTTPException(403, "Only the instructor or a TA of this course can do this.")
    return c


def course_member(db: Session, user: m.User, course_id: int) -> m.Course:
    c = get_course(db, course_id)
    if not (is_course_staff(db, user, c) or is_enrolled(db, user, c)):
        raise HTTPException(403, "You are not enrolled in this course.")
    return c


def get_assignment(db: Session, assignment_id: int) -> m.Assignment:
    a = db.get(m.Assignment, assignment_id)
    if not a:
        raise HTTPException(404, "Assignment not found.")
    return a


def assignment_staff(db: Session, user: m.User, assignment_id: int) -> m.Assignment:
    a = get_assignment(db, assignment_id)
    course_staff(db, user, a.course_id)
    return a


def assignment_member(db: Session, user: m.User, assignment_id: int) -> m.Assignment:
    a = get_assignment(db, assignment_id)
    c = course_member(db, user, a.course_id)
    if a.status != "published" and not is_course_staff(db, user, c):
        raise HTTPException(404, "Assignment not found.")
    return a


def user_json(u: m.User):
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "active": u.active,
            "notify_prefs": u.notify_prefs or {}, "created_at": iso(u.created_at),
            "locked": bool(u.locked_until and u.locked_until > m.now())}


def course_json(c: m.Course, staff: bool, db: Session | None = None):
    d = {"id": c.id, "name": c.name, "code": c.code, "semester": c.semester, "archived": c.archived,
         "owner": c.owner.name if c.owner else "", "is_staff": staff}
    if staff:
        d["join_code"] = c.join_code
    return d


def assignment_json(a: m.Assignment, staff: bool):
    d = {"id": a.id, "course_id": a.course_id, "course": f"{a.course.code} {a.course.name}" if a.course else "",
         "title": a.title, "statement": a.statement, "language": a.language, "deadline": iso(a.deadline),
         "status": a.status, "time_limit_ms": a.time_limit_ms, "memory_mb": a.memory_mb,
         "max_submissions": a.max_submissions, "late_allowed": a.late_allowed, "starter_code": a.starter_code,
         "categories": a.categories or [], "is_past_deadline": a.deadline < m.now()}
    return d


def test_json(t: m.TestCase, staff: bool):
    if not staff and t.hidden:  # 2.3, 6.4
        return {"id": t.id, "hidden": True, "weight": t.weight}
    return {"id": t.id, "input": t.input, "expected_output": t.expected_output, "hidden": t.hidden,
            "weight": t.weight, "suspect": t.suspect, "suspect_reason": t.suspect_reason}


def submission_summary(s: m.Submission):
    return {"id": s.id, "assignment_id": s.assignment_id, "assignment": s.assignment.title if s.assignment else "",
            "student": {"id": s.student.id, "name": s.student.name, "email": s.student.email} if s.student else None,
            "language": s.language, "status": s.status, "verdict": s.verdict, "score": s.score,
            "final_score": s.final_score, "late_days": s.late_days, "created_at": iso(s.created_at),
            "overridden": s.override_score is not None, "tags": [t.category_key for t in s.tags]}


def submission_detail(db: Session, s: m.Submission, staff: bool):
    d = submission_summary(s)
    d["code"] = s.code
    d["compile_output"] = s.compile_output
    d["raw_score"] = s.raw_score
    d["override_comment"] = s.override_comment
    d["ta_label"] = s.ta_label if staff else ""
    job = db.scalar(select(m.Job).where(m.Job.submission_id == s.id).order_by(m.Job.id.desc()))
    if job and s.status == "queued":
        d["queue_position"] = len(db.scalars(select(m.Job.id).where(m.Job.status == "waiting", m.Job.id < job.id)).all()) + 1
    results = []
    for i, r in enumerate(s.results, 1):
        hidden = bool(r.test and r.test.hidden)
        item = {"n": i, "verdict": r.verdict, "hidden": hidden, "runtime_ms": r.runtime_ms, "memory_kb": r.memory_kb,
                "limit_exceeded": r.limit_exceeded, "weight": r.test.weight if r.test else 0}
        if staff or not hidden:  # 12.4: details for public tests only
            item.update({"input": r.test.input if r.test else "", "expected": r.test.expected_output if r.test else "",
                         "stdout": r.stdout, "stderr": r.stderr, "exit_code": r.exit_code})
        results.append(item)
    d["results"] = results
    cats = {c.key: c.name for c in db.scalars(select(m.MisconceptionCategory))}
    d["feedback"] = [{"id": t.id, "key": t.category_key, "name": cats.get(t.category_key, "Unclassified"),
                      "confidence": t.confidence, "explanation": t.explanation, "hint": t.hint,
                      "hint_withheld": t.hint_withheld, "helpful": t.helpful} for t in s.tags]
    d["comments"] = [{"id": c.id, "author": c.author.name, "role": c.author.role, "body": c.body, "created_at": iso(c.created_at)}
                     for c in db.scalars(select(m.Comment).where(m.Comment.submission_id == s.id).order_by(m.Comment.id))]
    d["rereviews"] = [{"id": r.id, "reason": r.reason, "status": r.status, "reply": r.reply, "created_at": iso(r.created_at)}
                      for r in db.scalars(select(m.ReReviewRequest).where(m.ReReviewRequest.submission_id == s.id).order_by(m.ReReviewRequest.id))]
    return d
