"""ICourse port, course part: courses, enrolment, TAs, announcements (FR3, 22.3)."""
import csv
import io
import secrets

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..services.identity import current_user, hasher, staff_only
from ..services.notifications import NotificationManager
from .common import course_json, course_member, course_staff, is_course_staff, iso

router = APIRouter(prefix="/api", tags=["courses"])


class CourseIn(BaseModel):
    name: str
    code: str
    semester: str


class CourseUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    semester: str | None = None
    archived: bool | None = None


class JoinIn(BaseModel):
    join_code: str


class EmailIn(BaseModel):
    email: str


class AnnouncementIn(BaseModel):
    title: str
    body: str


def new_join_code(db: Session) -> str:
    while True:
        code = secrets.token_hex(3).upper()
        if not db.scalar(select(m.Course).where(m.Course.join_code == code)):
            return code


@router.get("/courses")
def my_courses(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    if user.role == "admin":
        courses = db.scalars(select(m.Course).order_by(m.Course.id.desc())).all()
    else:
        owned = db.scalars(select(m.Course).where(m.Course.owner_id == user.id)).all()
        enrolled = [e.course for e in db.scalars(select(m.Enrollment).where(m.Enrollment.user_id == user.id))]
        courses = {c.id: c for c in owned + enrolled}.values()
    return [course_json(c, is_course_staff(db, user, c)) for c in sorted(courses, key=lambda c: (c.archived, -c.id))]


@router.post("/courses")
def create_course(body: CourseIn, db: Session = Depends(get_db), user: m.User = Depends(staff_only)):
    c = m.Course(name=body.name.strip(), code=body.code.strip(), semester=body.semester.strip(),
                 join_code=new_join_code(db), owner_id=user.id)
    db.add(c)
    db.commit()
    return course_json(c, True)


@router.get("/courses/{course_id}")
def get_course(course_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = course_member(db, user, course_id)
    return course_json(c, is_course_staff(db, user, c))


@router.put("/courses/{course_id}")
def update_course(course_id: int, body: CourseUpdate, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = course_staff(db, user, course_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    db.commit()
    return course_json(c, True)


@router.post("/courses/join")
def join_course(body: JoinIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = db.scalar(select(m.Course).where(m.Course.join_code == body.join_code.strip().upper()))
    if not c or c.archived:
        raise HTTPException(404, "No active course has this join code.")
    if not db.scalar(select(m.Enrollment).where(m.Enrollment.course_id == c.id, m.Enrollment.user_id == user.id)):
        db.add(m.Enrollment(course_id=c.id, user_id=user.id, role="student"))
        db.commit()
    return course_json(c, False)


@router.get("/courses/{course_id}/members")
def members(course_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    course_staff(db, user, course_id)
    rows = db.scalars(select(m.Enrollment).where(m.Enrollment.course_id == course_id)).all()
    return [{"user_id": e.user_id, "name": e.user.name, "email": e.user.email, "role": e.role} for e in rows]


@router.post("/courses/{course_id}/roster")
async def upload_roster(course_id: int, file: UploadFile = File(...), db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """CSV with columns email,name. Unknown students get an account and an e-mail with a temporary password (3.2)."""
    c = course_staff(db, user, course_id)
    text = (await file.read()).decode(errors="replace")
    added = created = 0
    for row in csv.reader(io.StringIO(text)):
        if not row or "@" not in row[0]:
            continue
        email = row[0].strip().lower()
        name = row[1].strip() if len(row) > 1 and row[1].strip() else email.split("@")[0]
        u = db.scalar(select(m.User).where(m.User.email == email))
        if not u:
            temp = secrets.token_urlsafe(8)
            u = m.User(email=email, name=name, role="student", password_hash=hasher.hash(temp))
            db.add(u)
            db.flush()
            NotificationManager.send_mail(db, email, f"You were added to {c.code} on CodeLens",
                                          f"Log in with {email} and the temporary password {temp}, then change it on your profile page.")
            created += 1
        if not db.scalar(select(m.Enrollment).where(m.Enrollment.course_id == c.id, m.Enrollment.user_id == u.id)):
            db.add(m.Enrollment(course_id=c.id, user_id=u.id, role="student"))
            added += 1
    db.commit()
    return {"enrolled": added, "accounts_created": created}


@router.post("/courses/{course_id}/tas")
def add_ta(course_id: int, body: EmailIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = course_staff(db, user, course_id)
    u = db.scalar(select(m.User).where(m.User.email == body.email.strip().lower()))
    if not u or u.role not in ("instructor", "admin"):
        raise HTTPException(400, "A TA must have an Instructor / TA account.")
    e = db.scalar(select(m.Enrollment).where(m.Enrollment.course_id == c.id, m.Enrollment.user_id == u.id))
    if e:
        e.role = "ta"
    else:
        db.add(m.Enrollment(course_id=c.id, user_id=u.id, role="ta"))
    db.commit()
    return {"ok": True}


@router.delete("/courses/{course_id}/members/{user_id}")
def remove_member(course_id: int, user_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    course_staff(db, user, course_id)
    e = db.scalar(select(m.Enrollment).where(m.Enrollment.course_id == course_id, m.Enrollment.user_id == user_id))
    if e:
        db.delete(e)
        db.commit()
    return {"ok": True}


@router.get("/courses/{course_id}/announcements")
def announcements(course_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    course_member(db, user, course_id)
    rows = db.scalars(select(m.Announcement).where(m.Announcement.course_id == course_id).order_by(m.Announcement.id.desc())).all()
    return [{"id": a.id, "title": a.title, "body": a.body, "author": a.author.name, "created_at": iso(a.created_at)} for a in rows]


@router.post("/courses/{course_id}/announcements")
def post_announcement(course_id: int, body: AnnouncementIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    c = course_staff(db, user, course_id)
    if c.archived:
        raise HTTPException(400, "This course is archived and read-only.")
    db.add(m.Announcement(course_id=c.id, author_id=user.id, title=body.title, body=body.body))
    for e in db.scalars(select(m.Enrollment).where(m.Enrollment.course_id == c.id, m.Enrollment.role == "student")):
        NotificationManager.notify(db, e.user, "announcement", f"{c.code}: {body.title}", f"/courses/{c.id}")
    db.commit()
    return {"ok": True}
