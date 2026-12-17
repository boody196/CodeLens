"""IInsight port: feedback votes (14.4), misconception catalog (FR15), analytics (FR16, FR20) and
similarity (FR18, FR19). Analytics is SS9; it reads tags through the tag queries of SS8."""
import csv
import io
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..services.feedback import CatalogManager
from ..services.identity import current_user, staff_only
from ..services.similarity import FlagManager, ReportManager, comparison
from .common import assignment_staff, course_staff, iso

router = APIRouter(prefix="/api", tags=["insight"])


class VoteIn(BaseModel):
    helpful: bool


class CategoryIn(BaseModel):
    key: str | None = None
    name: str
    explanation: str
    hint: str
    enabled: bool = True
    threshold: float = 0.5


class FlagIn(BaseModel):
    status: str
    note: str = ""


# ----- Feedback -----
@router.post("/tags/{tag_id}/vote")
def vote(tag_id: int, body: VoteIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    t = db.get(m.Tag, tag_id)
    if not t:
        raise HTTPException(404, "Tag not found.")
    s = db.get(m.Submission, t.submission_id)
    if s.student_id != user.id:
        raise HTTPException(403, "Only the student can rate this feedback.")
    t.helpful = body.helpful
    db.commit()
    return {"ok": True}


# ----- Catalog (FR15) -----
def cat_json(c: m.MisconceptionCategory, db: Session):
    tags = db.scalars(select(m.Tag).where(m.Tag.category_key == c.key)).all()
    votes = [t.helpful for t in tags if t.helpful is not None]
    return {"id": c.id, "key": c.key, "name": c.name, "explanation": c.explanation, "hint": c.hint, "enabled": c.enabled,
            "threshold": float((c.rule or {}).get("threshold", 0.5)), "times_used": len(tags),
            "helpful_pct": round(100 * sum(votes) / len(votes)) if votes else None}


@router.get("/catalog")
def catalog(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return [cat_json(c, db) for c in CatalogManager.all(db)]


@router.post("/catalog")
def add_category(body: CategoryIn, db: Session = Depends(get_db), user: m.User = Depends(staff_only)):
    key = (body.key or body.name).strip().lower().replace(" ", "_")
    if db.scalar(select(m.MisconceptionCategory).where(m.MisconceptionCategory.key == key)):
        raise HTTPException(409, "A category with this key exists.")
    c = m.MisconceptionCategory(key=key, name=body.name, explanation=body.explanation, hint=body.hint,
                                enabled=body.enabled, rule={"threshold": body.threshold})
    db.add(c)
    db.commit()
    return cat_json(c, db)


@router.put("/catalog/{cat_id}")
def edit_category(cat_id: int, body: CategoryIn, db: Session = Depends(get_db), user: m.User = Depends(staff_only)):
    c = db.get(m.MisconceptionCategory, cat_id)
    if not c:
        raise HTTPException(404, "Category not found.")
    c.name, c.explanation, c.hint, c.enabled = body.name, body.explanation, body.hint, body.enabled
    c.rule = {**(c.rule or {}), "threshold": max(0.0, min(1.0, body.threshold))}
    db.commit()
    return cat_json(c, db)


@router.get("/catalog/accuracy")
def accuracy(assignment_id: int | None = None, db: Session = Depends(get_db), user: m.User = Depends(staff_only)):
    return CatalogManager.accuracy(db, assignment_id)


# ----- Student analytics (FR16, 20.2) -----
@router.get("/me/weakspots")
def weakspots(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    subs = db.scalars(select(m.Submission).where(m.Submission.student_id == user.id).order_by(m.Submission.created_at)).all()
    names = {c.key: c.name for c in CatalogManager.all(db)}
    counts: Counter = Counter()
    trend: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    links: dict[str, list] = defaultdict(list)
    weeks = []
    for s in subs:
        wk = s.created_at.strftime("%Y-W%W")
        if wk not in weeks:
            weeks.append(wk)
        for t in s.tags:
            if t.category_key == "unclassified":
                continue
            counts[t.category_key] += 1
            trend[t.category_key][wk] += 1
            links[t.category_key].append({"id": s.id, "assignment": s.assignment.title, "created_at": iso(s.created_at)})
    cats = [{"key": k, "name": names.get(k, k), "count": c, "trend": [trend[k].get(w, 0) for w in weeks],
             "submissions": links[k][-10:][::-1]} for k, c in counts.most_common()]
    return {"weeks": weeks, "categories": cats, "top3": cats[:3], "total_submissions": len(subs)}


@router.get("/me/progress")
def progress(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    subs = db.scalars(select(m.Submission).where(m.Submission.student_id == user.id).order_by(m.Submission.created_at)).all()
    by_a: dict[int, dict] = {}
    for s in subs:
        d = by_a.setdefault(s.assignment_id, {"assignment_id": s.assignment_id, "assignment": s.assignment.title,
                                             "course": s.assignment.course.code, "deadline": iso(s.assignment.deadline),
                                             "attempts": 0, "best": None, "tags": Counter()})
        d["attempts"] += 1
        if s.final_score is not None and (d["best"] is None or s.final_score > d["best"]):
            d["best"] = s.final_score
        for t in s.tags:
            if t.category_key != "unclassified":
                d["tags"][t.category_key] += 1
    out = []
    for d in by_a.values():
        d["tags"] = dict(d["tags"])
        out.append(d)
    return out


# ----- Instructor analytics (20.1, 20.3) -----
@router.get("/courses/{course_id}/heatmap")
def heatmap(course_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    course_staff(db, user, course_id)
    assignments = db.scalars(select(m.Assignment).where(m.Assignment.course_id == course_id).order_by(m.Assignment.deadline)).all()
    cats = [c for c in CatalogManager.all(db) if c.enabled]
    cells = {}
    students = {}
    for a in assignments:
        subs = db.scalars(select(m.Submission).where(m.Submission.assignment_id == a.id)).all()
        students[a.id] = len({s.student_id for s in subs})
        per_cat = defaultdict(set)
        for s in subs:
            for t in s.tags:
                per_cat[t.category_key].add(s.student_id)
        for c in cats:
            cells[f"{c.key}:{a.id}"] = len(per_cat.get(c.key, ()))
    return {"assignments": [{"id": a.id, "title": a.title, "students": students[a.id]} for a in assignments],
            "categories": [{"key": c.key, "name": c.name} for c in cats], "cells": cells}


@router.get("/assignments/{assignment_id}/grades.csv")
def grades_csv(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    students = [e.user for e in db.scalars(select(m.Enrollment).where(m.Enrollment.course_id == a.course_id, m.Enrollment.role == "student"))]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["email", "name", "attempts", "best_score", "late_days", "overridden"])
    for u in students:
        subs = db.scalars(select(m.Submission).where(m.Submission.assignment_id == a.id, m.Submission.student_id == u.id)).all()
        best = max(subs, key=lambda s: s.final_score or 0, default=None)
        w.writerow([u.email, u.name, len(subs), best.final_score if best else "", best.late_days if best else "",
                    "yes" if best and best.override_score is not None else ""])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="grades-assignment-{a.id}.csv"'})


# ----- Similarity (FR18, FR19) -----
def pair_json(p: m.SimilarityPair, full: bool = False):
    d = {"id": p.id, "score": p.score, "status": p.status, "note": p.note,
         "a": {"submission_id": p.sub_a_id, "student": p.sub_a.student.name, "email": p.sub_a.student.email},
         "b": {"submission_id": p.sub_b_id, "student": p.sub_b.student.name, "email": p.sub_b.student.email}}
    if full:
        d["a"]["code"], d["b"]["code"] = p.sub_a.code, p.sub_b.code
        d["matches"] = p.matches
        d["assignment_id"] = p.assignment_id
    return d


@router.post("/assignments/{assignment_id}/similarity/run")
def run_similarity(assignment_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    run = comparison.start(db, a)
    return {"run_id": run.id, "status": run.status}


@router.get("/assignments/{assignment_id}/similarity")
def similarity(assignment_id: int, threshold: float = 0, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    run = db.scalar(select(m.SimilarityRun).where(m.SimilarityRun.assignment_id == a.id).order_by(m.SimilarityRun.id.desc()))
    return {"run": {"id": run.id, "status": run.status, "pairs_compared": run.pairs_compared, "created_at": iso(run.created_at)} if run else None,
            "pairs": [pair_json(p) for p in ReportManager.pairs(db, a.id, threshold)]}


@router.get("/similarity/pairs/{pair_id}")
def pair_detail(pair_id: int, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    p = db.get(m.SimilarityPair, pair_id)
    if not p:
        raise HTTPException(404, "Pair not found.")
    assignment_staff(db, user, p.assignment_id)
    return pair_json(p, True)


@router.put("/similarity/pairs/{pair_id}")
def flag_pair(pair_id: int, body: FlagIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    p = db.get(m.SimilarityPair, pair_id)
    if not p:
        raise HTTPException(404, "Pair not found.")
    assignment_staff(db, user, p.assignment_id)
    FlagManager.flag(db, p, body.status, body.note)
    return pair_json(p)


@router.get("/assignments/{assignment_id}/similarity/export.{fmt}")
def export(assignment_id: int, fmt: str, threshold: float = 0, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    a = assignment_staff(db, user, assignment_id)
    pairs = ReportManager.pairs(db, a.id, threshold)
    if fmt == "csv":
        return Response(ReportManager.csv(pairs), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="similarity-{a.id}.csv"'})
    if fmt == "pdf":
        return Response(ReportManager.pdf(a.title, pairs), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="similarity-{a.id}.pdf"'})
    raise HTTPException(400, "Format must be csv or pdf.")
