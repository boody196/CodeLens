"""SS7 Judging Engine (FR12): compares outputs, gives each test one verdict and computes the score."""
from .sandbox import ExecResult

ACCEPTED, WRONG, RUNTIME, TIME, MEMORY, COMPILE = (
    "Accepted", "Wrong Answer", "Runtime Error", "Time Limit", "Memory Limit", "Compile Error")


def normalize_output(text: str) -> str:
    """Ignore trailing whitespace on every line and trailing blank lines (12.1)."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


class JudgeManager:
    @staticmethod
    def verdict(res: ExecResult, expected: str) -> str:
        if res.limit_exceeded == "time":
            return TIME
        if res.limit_exceeded == "memory":
            return MEMORY
        if res.exit_code != 0:
            return RUNTIME
        return ACCEPTED if normalize_output(res.stdout) == normalize_output(expected) else WRONG

    @staticmethod
    def raw_score(verdicts: list[str], weights: list[float]) -> float:
        total = sum(weights) or 1.0
        got = sum(w for v, w in zip(verdicts, weights) if v == ACCEPTED)
        return round(100.0 * got / total, 2)

    @staticmethod
    def overall(verdicts: list[str]) -> str:
        for v in verdicts:
            if v != ACCEPTED:
                return v
        return ACCEPTED if verdicts else "No tests"
