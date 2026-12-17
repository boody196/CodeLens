"""SS10 Similarity Engine (FR17-FR19): ParserManager, NormalizerManager (a list of NormalizationStep
subclasses), ComparisonManager, ReportManager and FlagManager."""
import ast
import builtins
import csv
import difflib
import hashlib
import io
import re
import threading
from abc import ABC, abstractmethod
from itertools import combinations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import SERVERLESS, SessionLocal

K = 5  # k-gram size
WINDOW = 4  # winnowing window


# ----- Normalization steps (17.2, 17.3) -----
class NormalizationStep(ABC):
    @abstractmethod
    def apply(self, tree: ast.AST) -> ast.AST: ...


class RemoveDocstrings(NormalizationStep):
    def apply(self, tree):
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
                body.pop(0)
                if not body:
                    body.append(ast.Pass())
        return tree


class RenameIdentifiers(ast.NodeTransformer, NormalizationStep):
    KEEP = set(dir(builtins))

    def apply(self, tree):
        return self.visit(tree)

    def visit_Name(self, node):
        if node.id not in self.KEEP:
            node.id = "V"
        return node

    def visit_arg(self, node):
        node.arg = "V"
        node.annotation = None
        return node

    def visit_FunctionDef(self, node):
        node.name = "F"
        self.generic_visit(node)
        return node

    def visit_Attribute(self, node):
        self.generic_visit(node)
        return node


class LiteralsToTypes(ast.NodeTransformer, NormalizationStep):
    def apply(self, tree):
        return self.visit(tree)

    def visit_Constant(self, node):
        return ast.Name(id=f"<{type(node.value).__name__}>", ctx=ast.Load())


class CanonicalOrder(ast.NodeTransformer, NormalizationStep):
    """Sorts commutative operands and runs of independent simple assignments (17.3)."""
    COMMUTATIVE = (ast.Add, ast.Mult, ast.BitAnd, ast.BitOr, ast.BitXor)

    def apply(self, tree):
        tree = self.visit(tree)
        for node in ast.walk(tree):
            for attr in ("body", "orelse"):
                body = getattr(node, attr, None)
                if isinstance(body, list):
                    setattr(node, attr, self._sort_independent(body))
        return tree

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, self.COMMUTATIVE):
            l, r = ast.dump(node.left), ast.dump(node.right)
            if r < l:
                node.left, node.right = node.right, node.left
        return node

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        node.values.sort(key=ast.dump)
        return node

    @staticmethod
    def _sort_independent(body):
        out, run = [], []
        for st in body:
            if isinstance(st, ast.Assign) and not any(isinstance(n, ast.Call) for n in ast.walk(st.value)):
                run.append(st)
            else:
                out += sorted(run, key=ast.dump)
                run = []
                out.append(st)
        return out + sorted(run, key=ast.dump)


class ParserManager:
    """IParser."""

    @staticmethod
    def parse(code: str) -> ast.AST | None:
        try:
            return ast.parse(code)
        except SyntaxError:
            return None


class NormalizerManager:
    """INormalizer - turns code into a sequence of normalized tokens."""
    steps: list[NormalizationStep] = [RemoveDocstrings(), RenameIdentifiers(), LiteralsToTypes(), CanonicalOrder()]

    def tokens(self, code: str, language: str) -> list[str]:
        if language == "python":
            tree = ParserManager.parse(code)
            if tree is not None:
                for step in self.steps:
                    tree = step.apply(tree)
                return [self._node_token(n) for n in ast.walk(tree)]
        return self._lexical_tokens(code)

    @staticmethod
    def _node_token(n):
        t = type(n).__name__
        if isinstance(n, ast.Name):
            return f"{t}:{n.id}"
        if isinstance(n, (ast.BinOp, ast.AugAssign)):
            return f"{t}:{type(n.op).__name__}"
        if isinstance(n, ast.Compare):
            return f"{t}:" + ",".join(type(o).__name__ for o in n.ops)
        if isinstance(n, ast.Attribute):
            return f"{t}:{n.attr}"
        return t

    KEYWORDS = set("""auto bool break case char class const continue default do double else for if int long return
        short signed sizeof static struct switch unsigned void while using namespace include cin cout endl std vector
        string main true false""".split())

    def _lexical_tokens(self, code: str) -> list[str]:
        """Token-based normalization for C++ (and Python that does not parse)."""
        code = re.sub(r"//.*|/\*[\s\S]*?\*/|#.*", "", code)
        toks = re.findall(r"[A-Za-z_]\w*|\d+(?:\.\d+)?|\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'|<<|>>|[-+*/%=<>!&|]=?|[{}()\[\];,]", code)
        out = []
        for t in toks:
            if t[0].isdigit():
                out.append("NUM")
            elif t[0] in "\"'":
                out.append("STR")
            elif re.match(r"[A-Za-z_]", t):
                out.append(t if t in self.KEYWORDS else "ID")
            else:
                out.append(t)
        return out


def fingerprint(tokens: list[str]) -> set[int]:
    """Winnowed k-gram hashes of the normalized token stream (17.4)."""
    grams = [int(hashlib.md5(" ".join(tokens[i:i + K]).encode()).hexdigest()[:12], 16) for i in range(max(0, len(tokens) - K + 1))]
    if len(grams) <= WINDOW:
        return set(grams)
    return {min(grams[i:i + WINDOW]) for i in range(len(grams) - WINDOW + 1)}


def line_norm(line: str) -> str:
    s = re.sub(r"#.*|//.*", "", line).strip()
    s = re.sub(r"\"[^\"]*\"|'[^']*'", "S", s)
    s = re.sub(r"\b\d+(\.\d+)?\b", "N", s)
    s = re.sub(r"\b(?!(?:for|while|if|elif|else|return|def|in|range|print|int|input|len|and|or|not|cout|cin)\b)[A-Za-z_]\w*\b", "x", s)
    return re.sub(r"\s+", "", s)


def matching_blocks(code_a: str, code_b: str) -> list[list[int]]:
    """Line ranges that match after normalization, for the side-by-side view (19.2)."""
    la = [line_norm(x) for x in code_a.splitlines()]
    lb = [line_norm(x) for x in code_b.splitlines()]
    sm = difflib.SequenceMatcher(a=la, b=lb, autojunk=False)
    out = []
    for blk in sm.get_matching_blocks():
        if blk.size >= 2 or (blk.size == 1 and len(la[blk.a]) > 6):
            if any(la[blk.a + i] for i in range(blk.size)):
                out.append([blk.a + 1, blk.a + blk.size, blk.b + 1, blk.b + blk.size])
    return out


class ComparisonManager:
    """IComparison - compares every pair of final submissions (18.1), score 0-100 (18.2), ignoring
    starter code (18.3), in the background (18.4)."""
    normalizer = NormalizerManager()

    def start(self, db: Session, a: m.Assignment) -> m.SimilarityRun:
        run = m.SimilarityRun(assignment_id=a.id)
        db.add(run)
        db.commit()
        if SERVERLESS:
            self._run(run.id)  # no background threads on a serverless host
        else:
            threading.Thread(target=self._run, args=(run.id,), daemon=True).start()
        return run

    def _final_submissions(self, db: Session, assignment_id: int) -> list[m.Submission]:
        subs = db.scalars(select(m.Submission).where(m.Submission.assignment_id == assignment_id, m.Submission.status == "done")
                          .order_by(m.Submission.created_at)).all()
        last: dict[int, m.Submission] = {}
        for s in subs:
            last[s.student_id] = s
        return list(last.values())

    def _run(self, run_id: int):
        with SessionLocal() as db:
            run = db.get(m.SimilarityRun, run_id)
            a = db.get(m.Assignment, run.assignment_id)
            subs = self._final_submissions(db, a.id)
            starter = fingerprint(self.normalizer.tokens(a.starter_code, a.language)) if a.starter_code.strip() else set()
            prints: dict[int, set[int]] = {}
            for s in subs:
                fp = fingerprint(self.normalizer.tokens(s.code, s.language)) - starter
                prints[s.id] = fp
                row = db.scalar(select(m.Fingerprint).where(m.Fingerprint.submission_id == s.id))
                digest = hashlib.sha1(",".join(map(str, sorted(fp))).encode()).hexdigest()
                if row:
                    row.hashes, row.digest = sorted(fp), digest
                else:
                    db.add(m.Fingerprint(submission_id=s.id, hashes=sorted(fp), digest=digest))
            for old in db.scalars(select(m.SimilarityPair).where(m.SimilarityPair.assignment_id == a.id, m.SimilarityPair.status == "pending")):
                db.delete(old)
            reviewed = {(p.sub_a_id, p.sub_b_id) for p in db.scalars(select(m.SimilarityPair).where(m.SimilarityPair.assignment_id == a.id))}
            n = 0
            for x, y in combinations(subs, 2):
                n += 1
                fa, fb = prints[x.id], prints[y.id]
                if not fa or not fb:
                    continue
                score = round(100 * len(fa & fb) / len(fa | fb), 1)
                key = (x.id, y.id)
                if key in reviewed or (y.id, x.id) in reviewed:
                    continue
                db.add(m.SimilarityPair(run_id=run.id, assignment_id=a.id, sub_a_id=x.id, sub_b_id=y.id, score=score,
                                        matches=matching_blocks(x.code, y.code)))
            run.pairs_compared, run.status, run.finished_at = n, "done", m.now()
            db.commit()


class ReportManager:
    """IReport - pairs above the threshold, highest first (19.1), export as CSV or PDF (19.4)."""

    @staticmethod
    def pairs(db: Session, assignment_id: int, threshold: float):
        return db.scalars(select(m.SimilarityPair).where(m.SimilarityPair.assignment_id == assignment_id,
                                                         m.SimilarityPair.score >= threshold)
                          .order_by(m.SimilarityPair.score.desc())).all()

    @staticmethod
    def csv(pairs) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Pair", "Student A", "Submission A", "Student B", "Submission B", "Score", "Status", "Note"])
        for p in pairs:
            w.writerow([p.id, p.sub_a.student.email, p.sub_a_id, p.sub_b.student.email, p.sub_b_id, p.score, p.status, p.note])
        return buf.getvalue()

    @staticmethod
    def pdf(title: str, pairs) -> bytes:
        from fpdf import FPDF
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 10, f"CodeLens similarity report - {title}"[:90], new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 6, f"Generated {m.now():%Y-%m-%d %H:%M} UTC. Pairs are flagged for review, never accused.", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        widths = [12, 62, 62, 18, 30]
        for h, wd in zip(["Pair", "Student A", "Student B", "Score", "Status"], widths):
            pdf.cell(wd, 7, h, border=1)
        pdf.ln()
        pdf.set_font("Helvetica", "", 9)
        for p in pairs:
            for v, wd in zip([str(p.id), p.sub_a.student.email, p.sub_b.student.email, f"{p.score:.1f}", p.status], widths):
                pdf.cell(wd, 7, v[:40], border=1)
            pdf.ln()
        return bytes(pdf.output())


class FlagManager:
    """IFlag - mark a pair Reviewed, Dismissed or Escalated; escalation needs a note (19.3)."""

    @staticmethod
    def flag(db: Session, pair: m.SimilarityPair, status: str, note: str):
        if status not in ("reviewed", "dismissed", "escalated", "pending"):
            raise HTTPException(400, "Unknown status.")
        if status == "escalated" and not note.strip():
            raise HTTPException(400, "An escalation needs a note.")
        pair.status, pair.note = status, note.strip()
        db.commit()


comparison = ComparisonManager()
