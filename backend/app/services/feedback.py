"""SS8 Feedback Engine (FR13-FR15): SignalManager -> TaggingManager -> FeedbackManager, with the
HintGuardManager (14.3) and CatalogManager (15.1-15.4). Each misconception is a DetectionRule subclass,
so a new misconception is one new class (Open/Closed)."""
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .judging import ACCEPTED, COMPILE, RUNTIME, TIME, WRONG, normalize_output

NUM = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass
class FailureSignals:
    language: str
    code: str
    compile_error: str | None
    verdicts: list[str] = field(default_factory=list)
    stdouts: list[str] = field(default_factory=list)
    stderrs: list[str] = field(default_factory=list)
    exit_codes: list[int | None] = field(default_factory=list)
    expected: list[str] = field(default_factory=list)

    @property
    def all_stderr(self) -> str:
        return "\n".join(self.stderrs) + "\n" + (self.compile_error or "")

    def error_line(self) -> int | None:
        """Last 'line N' mentioned for main.py / main.cpp in an error trace."""
        hits = re.findall(r'main\.(?:py|cpp)"?,? (?:line |:)(\d+)', self.all_stderr)
        if not hits:
            hits = re.findall(r"main\.cpp:(\d+):", self.all_stderr)
        return int(hits[-1]) if hits else None


class SignalManager:
    """Extracts failure signals from the verdicts, error messages and outputs (13.1)."""

    @staticmethod
    def extract(sub: m.Submission) -> FailureSignals:
        s = FailureSignals(language=sub.language, code=sub.code, compile_error=sub.compile_output or None)
        for r in sub.results:
            s.verdicts.append(r.verdict)
            s.stdouts.append(r.stdout or "")
            s.stderrs.append(r.stderr or "")
            s.exit_codes.append(r.exit_code)
            s.expected.append(r.test.expected_output if r.test else "")
        return s


def find_line(code: str, pattern: str) -> int | None:
    rx = re.compile(pattern)
    for i, ln in enumerate(code.splitlines(), 1):
        if rx.search(ln):
            return i
    return None


# ----- DetectionRule hierarchy -----
class DetectionRule(ABC):
    key: str = ""

    @abstractmethod
    def matches(self, s: FailureSignals) -> tuple[float, int | None]:
        """Returns a confidence in [0, 1] and, when known, the code line to look at."""


class SyntaxErrorRule(DetectionRule):
    key = "syntax_error"

    def matches(self, s):
        if s.compile_error or re.search(r"SyntaxError|IndentationError|TabError", s.all_stderr):
            return 0.95, s.error_line()
        return 0.0, None


class UninitializedVariableRule(DetectionRule):
    key = "uninitialized_variable"

    def matches(self, s):
        if re.search(r"UnboundLocalError|NameError", s.all_stderr):
            return 0.9, s.error_line()
        if s.language == "cpp" and WRONG in s.verdicts:
            read = set(re.findall(r">>\s*(\w+)", s.code))
            for i, ln in enumerate(s.code.splitlines(), 1):
                mt = re.match(r"^\s*(?:int|long long|long|double|float)\s+(\w+)\s*;", ln)
                if mt and mt.group(1) not in read:
                    return 0.6, i
        return 0.0, None


class OffByOneRule(DetectionRule):
    key = "off_by_one"

    def matches(self, s):
        conf = 0.0
        for v, out, exp in zip(s.verdicts, s.stdouts, s.expected):
            if v != WRONG:
                continue
            a, e = normalize_output(out).split("\n"), normalize_output(exp).split("\n")
            if abs(len(a) - len(e)) == 1 and len(e) > 1:
                conf = max(conf, 0.8)
            na, ne = NUM.findall(out), NUM.findall(exp)
            if len(na) == len(ne) and na:
                try:
                    diffs = [abs(float(x) - float(y)) for x, y in zip(na, ne)]
                    if any(d == 1 for d in diffs):
                        conf = max(conf, 0.75)
                except ValueError:
                    pass
            if len(na) == len(ne) + 1 or len(na) + 1 == len(ne):
                conf = max(conf, 0.7)
        ln = find_line(s.code, r"range\(\s*1\s*,|range\([^)]*[-+]\s*1\s*\)|<=\s*\w+|<\s*\w+\s*-\s*1")
        return conf, ln


class WrongLoopBoundRule(DetectionRule):
    key = "wrong_loop_bound"

    def matches(self, s):
        if WRONG not in s.verdicts:
            return 0.0, None
        ln = find_line(s.code, r"range\(\s*len\([^)]*\)\s*-\s*\d+\s*\)|range\(\s*\w+\s*-\s*\d+\s*\)|\[\s*:\s*-?\s*\w*\s*-\s*\d+\s*\]|for\s*\(.*;\s*\w+\s*<=?\s*\w+\s*-\s*\d+\s*;")
        return (0.65, ln) if ln else (0.0, None)


class IntegerOverflowRule(DetectionRule):
    key = "integer_overflow"

    def matches(self, s):
        if s.language != "cpp" or WRONG not in s.verdicts:
            return 0.0, None
        for v, out, exp in zip(s.verdicts, s.stdouts, s.expected):
            if v != WRONG:
                continue
            big = [x for x in NUM.findall(exp) if "." not in x and abs(int(x)) > 2**31 - 1]
            neg = [x for x in NUM.findall(out) if x.startswith("-")] and not [x for x in NUM.findall(exp) if x.startswith("-")]
            if big or neg:
                return 0.85, find_line(s.code, r"\bint\s+\w+")
        return 0.0, None


class IndexOutOfRangeRule(DetectionRule):
    key = "index_out_of_range"

    def matches(self, s):
        if re.search(r"IndexError|KeyError|out_of_range", s.all_stderr) or -11 in s.exit_codes:
            return 0.9, s.error_line()
        return 0.0, None


class InfiniteLoopRule(DetectionRule):
    key = "infinite_loop"

    def matches(self, s):
        if TIME in s.verdicts:
            return 0.8, find_line(s.code, r"\bwhile\b") or find_line(s.code, r"\bfor\b")
        return 0.0, None


class TypeConversionRule(DetectionRule):
    key = "type_conversion"

    def matches(self, s):
        if re.search(r"TypeError|ValueError: invalid literal|could not convert", s.all_stderr):
            return 0.85, s.error_line() or find_line(s.code, r"input\(")
        return 0.0, None


class OutputFormatRule(DetectionRule):
    key = "output_format"

    def matches(self, s):
        def squash(t):
            return re.sub(r"[\s,;:]+", " ", t).strip().lower()
        for v, out, exp in zip(s.verdicts, s.stdouts, s.expected):
            if v == WRONG and squash(out) == squash(exp):
                return 0.9, find_line(s.code, r"print|cout")
        return 0.0, None


class DivisionByZeroRule(DetectionRule):
    key = "division_by_zero"

    def matches(self, s):
        if "ZeroDivisionError" in s.all_stderr or -8 in s.exit_codes:
            return 0.95, s.error_line() or find_line(s.code, r"[/%]")
        return 0.0, None


class RecursionDepthRule(DetectionRule):
    key = "missing_base_case"

    def matches(self, s):
        if "RecursionError" in s.all_stderr:
            return 0.9, s.error_line()
        return 0.0, None


class InputReadingRule(DetectionRule):
    key = "input_reading"

    def matches(self, s):
        if re.search(r"EOFError|NoSuchElement", s.all_stderr):
            return 0.9, s.error_line() or find_line(s.code, r"input\(|cin")
        return 0.0, None


class MissingEdgeCaseRule(DetectionRule):
    key = "missing_edge_case"

    def matches(self, s):
        if ACCEPTED in s.verdicts and WRONG in s.verdicts:
            return 0.6, None
        return 0.0, None


RULES: list[DetectionRule] = [SyntaxErrorRule(), UninitializedVariableRule(), OffByOneRule(), WrongLoopBoundRule(),
                              IntegerOverflowRule(), IndexOutOfRangeRule(), InfiniteLoopRule(), TypeConversionRule(),
                              OutputFormatRule(), DivisionByZeroRule(), RecursionDepthRule(), InputReadingRule(),
                              MissingEdgeCaseRule()]

DEFAULT_CATALOG = [
    ("syntax_error", "Syntax / compile error",
     "The program could not start because the code is not valid for the language: a missing colon, bracket or semicolon, wrong indentation, or a typo in a keyword.",
     "Read the first error message from the top and check the line it names and the line just before it."),
    ("uninitialized_variable", "Uninitialized variable",
     "A variable is used before it was given a value. In Python this raises NameError; in C++ the variable holds a garbage value.",
     "Find where the variable gets its first value. Is that line always executed before the variable is read?"),
    ("off_by_one", "Off-by-one error",
     "Your answer is off by exactly one, or you produce one item too many or too few. This usually comes from a loop that starts or stops one step early or late.",
     "Trace your loop by hand for the smallest input. Write down the first and the last value of the loop variable."),
    ("wrong_loop_bound", "Wrong loop bound",
     "The loop does not visit every element it should: its upper bound skips the last element or goes past it.",
     "Check the stop value of the loop. Should the last element be included?"),
    ("integer_overflow", "Integer overflow",
     "A value grew beyond what a 32-bit int can hold (about 2.1 billion), so it wrapped around to a wrong or negative number.",
     "Estimate the largest value your variables can reach for the biggest input. Which type can hold it?"),
    ("index_out_of_range", "Index out of range",
     "The program reads a position of a list or array that does not exist, such as index n of a list of size n.",
     "Print the index and the length just before the failing line. What is the largest valid index?"),
    ("infinite_loop", "Infinite loop or too slow",
     "The program did not finish within the time limit. Either a loop never stops, or the algorithm does far too much work for large inputs.",
     "Make sure the loop variable moves toward the stop condition every iteration, then count how many steps your algorithm takes for the largest input."),
    ("type_conversion", "Missing type conversion",
     "Input is read as text. Using it as a number without converting it (or converting text that is not a number) raises a TypeError or ValueError.",
     "Look at how each value is read. Is it converted to the type you use it as?"),
    ("output_format", "Output format",
     "Your values are right, but the output is not formatted exactly as required (spaces, separators, line breaks or letter case).",
     "Compare your output with the sample output character by character."),
    ("division_by_zero", "Division by zero",
     "The program divided by zero, which happens when a divisor or a count can be 0 for some input.",
     "Which input makes the divisor 0? Handle that case before dividing."),
    ("missing_base_case", "Missing or wrong base case",
     "A recursive function keeps calling itself without reaching a stopping case, so the call stack runs out.",
     "Write down the smallest input. Does your function return without calling itself for it?"),
    ("input_reading", "Reading the input wrongly",
     "The program tries to read more input than the test gives, or reads it in a different layout (for example one value per line instead of all on one line).",
     "Compare the input format in the statement with each input() / cin in your code. How many lines does the input really have?"),
    ("missing_edge_case", "Missing edge case",
     "Your solution works for the typical tests but fails some others, usually the smallest, largest, empty or equal-value inputs.",
     "List the extreme inputs allowed by the statement (0, 1, empty, maximum, all equal) and test each by hand."),
]

GENERAL_HINT = "Re-read the problem statement and test your code on the smallest and largest inputs it allows."
THRESHOLD_DEFAULT = 0.5


class CatalogManager:
    """ICatalogService (FR15)."""

    @staticmethod
    def seed(db: Session):
        for key, name, expl, hint in DEFAULT_CATALOG:
            if not db.scalar(select(m.MisconceptionCategory).where(m.MisconceptionCategory.key == key)):
                db.add(m.MisconceptionCategory(key=key, name=name, explanation=expl, hint=hint,
                                               rule={"threshold": THRESHOLD_DEFAULT}))
        db.commit()

    @staticmethod
    def all(db: Session):
        return db.scalars(select(m.MisconceptionCategory).order_by(m.MisconceptionCategory.id)).all()

    @staticmethod
    def accuracy(db: Session, assignment_id: int | None = None) -> dict:
        """Agreement between automatic tags and TA labels on labelled submissions (15.4)."""
        stmt = select(m.Submission).where(m.Submission.ta_label != "")
        if assignment_id:
            stmt = stmt.where(m.Submission.assignment_id == assignment_id)
        subs = db.scalars(stmt).all()
        agree = sum(1 for s in subs if s.ta_label in {t.category_key for t in s.tags}
                    or (s.ta_label == "unclassified" and not s.tags))
        return {"labelled": len(subs), "agree": agree,
                "accuracy": round(100 * agree / len(subs), 1) if subs else None}


class HintGuardManager:
    """Withholds a hint that contains a line of the reference solution (14.3)."""

    @staticmethod
    def check(hint: str, reference_lines: set[str]) -> tuple[str, bool]:
        for ln in reference_lines:
            if ln and ln in hint:
                return GENERAL_HINT, True
        return hint, False


class TaggingManager:
    """Applies the rule set (13.2), stores confidence (13.3), labels Unclassified below threshold (13.4)."""

    @staticmethod
    def classify(db: Session, sub: m.Submission, reference_lines: set[str]) -> list[m.Tag]:
        for t in list(sub.tags):
            db.delete(t)
        sub.tags.clear()
        if sub.verdict == ACCEPTED:
            return []
        signals = SignalManager.extract(sub)
        catalog = {c.key: c for c in CatalogManager.all(db) if c.enabled}
        allowed = set(sub.assignment.categories or []) or set(catalog)
        found = []
        for rule in RULES:
            cat = catalog.get(rule.key)
            if not cat or rule.key not in allowed:
                continue
            conf, line = rule.matches(signals)
            threshold = float((cat.rule or {}).get("threshold", THRESHOLD_DEFAULT))
            if conf >= threshold:
                hint = cat.hint + (f" Start by looking around line {line} of your code." if line else "")
                hint, withheld = HintGuardManager.check(hint, reference_lines)
                found.append(m.Tag(submission_id=sub.id, category_key=rule.key, confidence=round(conf, 2),
                                   explanation=cat.explanation, hint=hint, hint_withheld=withheld))
        found.sort(key=lambda t: -t.confidence)
        found = found[:3]
        if not found:
            found = [m.Tag(submission_id=sub.id, category_key="unclassified", confidence=0.0,
                           explanation="CodeLens could not match this failure to a known misconception with enough confidence.",
                           hint=GENERAL_HINT)]
        for t in found:
            db.add(t)
        return found
