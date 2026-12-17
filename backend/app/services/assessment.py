"""SS3 Assessment Management (FR6-FR8): TestCaseManager, ReferenceManager, GradingPolicyManager and
GradeOverrideManager, with ILatePenalty and ITestImporter as the SOLID extension points."""
import io
import math
import zipfile
from abc import ABC, abstractmethod

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .judging import JudgeManager, normalize_output
from .platform import AuditLogManager
from .sandbox import LanguageRegistry, RunLimits, sandbox


# ----- ILatePenalty -----
class ILatePenalty(ABC):
    @abstractmethod
    def apply(self, score: float, late_days: int) -> float: ...


class PercentPerDayPenalty(ILatePenalty):
    def __init__(self, pct: float):
        self.pct = pct

    def apply(self, score, late_days):
        return round(max(0.0, score * (1 - self.pct * late_days / 100.0)), 2)


class NoLatePenalty(ILatePenalty):
    def apply(self, score, late_days):
        return score


# ----- ITestImporter -----
class ITestImporter(ABC):
    @abstractmethod
    def parse(self, data: bytes) -> list[tuple[str, str]]: ...


class ZipTestImporter(ITestImporter):
    """Reads pairs such as 1.in / 1.out (or input1.txt / output1.txt) from a ZIP file (6.2)."""

    def parse(self, data):
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise HTTPException(400, "The file is not a valid ZIP.")
        ins, outs = {}, {}
        for name in z.namelist():
            if name.endswith("/"):
                continue
            base = name.rsplit("/", 1)[-1]
            low = base.lower()
            text = z.read(name).decode(errors="replace")
            if low.endswith(".in"):
                ins[low[:-3]] = text
            elif low.endswith(".out") or low.endswith(".ans"):
                outs[low.rsplit(".", 1)[0]] = text
            elif low.startswith("input"):
                ins[low[5:].rsplit(".", 1)[0]] = text
            elif low.startswith("output"):
                outs[low[6:].rsplit(".", 1)[0]] = text
        keys = sorted(set(ins) & set(outs), key=lambda k: (len(k), k))
        if not keys:
            raise HTTPException(400, "No matching input/output pairs found (use 1.in / 1.out).")
        return [(ins[k], outs[k]) for k in keys]


class TestCaseManager:
    @staticmethod
    def list(db: Session, assignment_id: int):
        return db.scalars(select(m.TestCase).where(m.TestCase.assignment_id == assignment_id)
                          .order_by(m.TestCase.position, m.TestCase.id)).all()

    @staticmethod
    def add(db: Session, assignment_id: int, inp: str, out: str, hidden: bool, weight: float) -> m.TestCase:
        pos = len(TestCaseManager.list(db, assignment_id))
        t = m.TestCase(assignment_id=assignment_id, input=inp, expected_output=out, hidden=hidden,
                       weight=weight, position=pos)
        db.add(t)
        return t

    @staticmethod
    def import_zip(db: Session, assignment_id: int, data: bytes, hidden: bool, importer: ITestImporter = ZipTestImporter()):
        pairs = importer.parse(data)
        for inp, out in pairs:
            TestCaseManager.add(db, assignment_id, inp, out, hidden, 1.0)
        db.commit()
        return len(pairs)


class ReferenceManager:
    """IReferenceService - runs the reference solution on every test (7.2) and flags failures (7.3)."""

    @staticmethod
    def get(db: Session, assignment_id: int) -> m.ReferenceSolution | None:
        return db.scalar(select(m.ReferenceSolution).where(m.ReferenceSolution.assignment_id == assignment_id))

    @staticmethod
    def upload(db: Session, a: m.Assignment, code: str):
        ref = ReferenceManager.get(db, a.id)
        if ref:
            ref.code = code
            ref.uploaded_at = m.now()
        else:
            db.add(m.ReferenceSolution(assignment_id=a.id, code=code))
        db.commit()

    @staticmethod
    def generate_expected(db: Session, a: m.Assignment) -> dict:
        ref = ReferenceManager.get(db, a.id)
        if not ref:
            raise HTTPException(400, "Upload a reference solution first.")
        lang = LanguageRegistry.get(db, a.language)
        if not lang:
            raise HTTPException(400, f"Language {a.language} is not enabled.")
        tests = TestCaseManager.list(db, a.id)
        outcome = sandbox.run(lang, ref.code, [t.input for t in tests], RunLimits(a.time_limit_ms, a.memory_mb))
        if outcome.compile_error:
            raise HTTPException(400, "Reference solution does not compile:\n" + outcome.compile_error)
        stored = flagged = 0
        for t, res in zip(tests, outcome.results):
            v = JudgeManager.verdict(res, res.stdout)
            if v in ("Accepted",):
                t.expected_output = normalize_output(res.stdout)
                t.suspect, t.suspect_reason = False, ""
                stored += 1
            else:
                t.suspect = True
                t.suspect_reason = f"Reference solution: {v}" + (f" ({res.stderr.strip().splitlines()[-1]})" if res.stderr.strip() else "")
                flagged += 1
        db.commit()
        return {"stored": stored, "flagged": flagged}

    @staticmethod
    def code_lines(db: Session, assignment_id: int) -> set[str]:
        ref = ReferenceManager.get(db, assignment_id)
        if not ref:
            return set()
        return {ln.strip() for ln in ref.code.splitlines() if len(ln.strip()) >= 8}


class GradingPolicyManager:
    """IGradingPolicy - test weights live on the tests; the late penalty is here (8.2)."""

    @staticmethod
    def get(db: Session, assignment_id: int) -> m.GradingPolicy:
        p = db.scalar(select(m.GradingPolicy).where(m.GradingPolicy.assignment_id == assignment_id))
        if not p:
            p = m.GradingPolicy(assignment_id=assignment_id, late_penalty_pct=10.0)
            db.add(p)
            db.flush()
        return p

    @staticmethod
    def penalty(db: Session, a: m.Assignment) -> ILatePenalty:
        pct = GradingPolicyManager.get(db, a.id).late_penalty_pct
        return PercentPerDayPenalty(pct) if a.late_allowed and pct > 0 else NoLatePenalty()

    @staticmethod
    def late_days(a: m.Assignment, submitted_at) -> int:
        if submitted_at <= a.deadline:
            return 0
        return math.ceil((submitted_at - a.deadline).total_seconds() / 86400)


class GradeOverrideManager:
    """IGradeOverride - the only class that writes grade overrides to the audit log (8.3)."""

    @staticmethod
    def override(db: Session, actor: m.User, sub: m.Submission, score: float | None, comment: str):
        if score is not None and not comment.strip():
            raise HTTPException(400, "A written comment is required to override a grade.")
        if score is not None and not 0 <= score <= 100:
            raise HTTPException(400, "Score must be between 0 and 100.")
        old = sub.final_score
        sub.override_score = score
        sub.override_comment = comment.strip()
        AuditLogManager.record(db, actor, "grade_override",
                               f"submission #{sub.id} ({sub.student.email}): {old} -> {score}. {comment.strip()}")
        db.commit()
