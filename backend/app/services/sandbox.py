"""SS6 Sandbox Execution (FR11, FR21): RunManager, LanguageRegistry, LimitManager, ContainerManager.

The PM2 design runs each submission in a fresh Docker container (IContainerRuntime). Free hosting
platforms do not allow Docker-in-Docker, so the deployed build uses ProcessRuntime: a fresh temporary
folder per run, a cleared environment, and kernel resource limits (CPU time, memory, processes,
output size) set with setrlimit. Because ContainerManager only depends on IContainerRuntime, a
DockerRuntime can replace ProcessRuntime without changing RunManager (Dependency Inversion)."""
import json
import os
import resource
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m

LANG_CONFIG_FILE = Path(__file__).resolve().parent.parent / "languages.json"  # 21.4
MAX_OUTPUT_BYTES = 64 * 1024
SANDBOX_UID = 65534  # nobody


@dataclass
class RunLimits:
    time_ms: int = 2000
    memory_mb: int = 256
    processes: int = 64
    output_bytes: int = MAX_OUTPUT_BYTES


@dataclass
class ExecResult:
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = 0
    runtime_ms: int = 0
    memory_kb: int = 0
    limit_exceeded: str = ""  # "", "time", "memory", "output"


@dataclass
class RunOutcome:
    compile_error: str | None = None
    results: list[ExecResult] = field(default_factory=list)


# ----- LimitRule hierarchy (Open/Closed: a new limit is a new subclass) -----
class LimitRule(ABC):
    @abstractmethod
    def apply(self, limits: RunLimits) -> None: ...


class CpuTimeLimit(LimitRule):
    def apply(self, limits):
        sec = max(1, int(limits.time_ms / 1000 + 0.999))
        resource.setrlimit(resource.RLIMIT_CPU, (sec, sec + 1))


class MemoryLimit(LimitRule):
    def apply(self, limits):
        b = limits.memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (b, b))


class ProcessLimit(LimitRule):
    def apply(self, limits):
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (limits.processes, limits.processes))
        except (ValueError, OSError):
            pass


class FileSizeLimit(LimitRule):
    def apply(self, limits):
        resource.setrlimit(resource.RLIMIT_FSIZE, (limits.output_bytes * 4, limits.output_bytes * 4))


class NoNetwork(LimitRule):
    """Puts the run in an empty network namespace when the host allows it (Linux, root)."""

    def apply(self, limits):
        if os.getuid() == 0 and hasattr(os, "unshare"):
            try:
                os.unshare(os.CLONE_NEWNET)
            except OSError:
                pass  # not permitted on this host; the other limits still apply


class UnprivilegedUser(LimitRule):
    """When the server runs as root (inside Docker), student code runs as the 'nobody' user, so it cannot
    read the server's files, environment or database credentials."""

    def apply(self, limits):
        if os.getuid() == 0:
            os.setgroups([])
            os.setgid(SANDBOX_UID)
            os.setuid(SANDBOX_UID)


class LimitManager:
    """ILimits - the limits applied to every run (11.2)."""
    rules: list[LimitRule] = [CpuTimeLimit(), MemoryLimit(), ProcessLimit(), FileSizeLimit(), NoNetwork(), UnprivilegedUser()]

    def preexec(self, limits: RunLimits):
        def fn():
            os.setsid()
            for r in self.rules:
                r.apply(limits)
        return fn


# ----- IContainerRuntime -----
class IContainerRuntime(ABC):
    @abstractmethod
    def create(self) -> str: ...
    @abstractmethod
    def exec(self, box: str, cmd: str, stdin: str, limits: RunLimits, compile_step: bool = False) -> ExecResult: ...
    @abstractmethod
    def remove(self, box: str) -> None: ...


class ProcessRuntime(IContainerRuntime):
    def __init__(self, limit_manager: LimitManager):
        self.lm = limit_manager

    def create(self) -> str:
        box = tempfile.mkdtemp(prefix="codelens-run-")
        if os.getuid() == 0:
            os.chown(box, SANDBOX_UID, SANDBOX_UID)
        return box

    def exec(self, box, cmd, stdin, limits, compile_step=False):
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": box, "TMPDIR": box, "LANG": "C.UTF-8",
               "PYTHONDONTWRITEBYTECODE": "1"}
        run_limits = RunLimits(time_ms=max(limits.time_ms, 10000), memory_mb=max(limits.memory_mb, 1024),
                               processes=limits.processes, output_bytes=limits.output_bytes) if compile_step else limits
        wall = run_limits.time_ms / 1000 * 2 + 1
        start = time.perf_counter()
        argv = shlex.split(cmd)
        if argv and argv[0] in ("python3", "python"):
            # Use the server's own interpreter. Serverless hosts (Vercel) keep Python outside /usr/bin and
            # need its library path, which the cleared environment would otherwise drop.
            argv[0] = sys.executable
            env["PATH"] = os.path.dirname(sys.executable) + ":" + env["PATH"]
            if os.getenv("LD_LIBRARY_PATH"):
                env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
        elif argv and not argv[0].startswith("./"):
            found = shutil.which(argv[0])
            if not found:
                return ExecResult(stderr=f"{argv[0]}: not installed on this server", exit_code=127)
            argv[0] = found
        try:
            p = subprocess.Popen(argv, cwd=box, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, preexec_fn=self.lm.preexec(run_limits))
        except (OSError, subprocess.SubprocessError) as exc:
            return ExecResult(stderr=f"Could not start the program: {exc}", exit_code=127)
        out_chunks, err_chunks = [], []

        def pump(stream, sink):
            while True:
                b = stream.read(65536)
                if not b:
                    break
                if sum(len(x) for x in sink) < limits.output_bytes * 2:
                    sink.append(b)

        threads = [threading.Thread(target=pump, args=(p.stdout, out_chunks), daemon=True),
                   threading.Thread(target=pump, args=(p.stderr, err_chunks), daemon=True)]
        for t in threads:
            t.start()
        try:
            p.stdin.write(stdin.encode())
            p.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        timed_out = False
        deadline = start + wall
        rc, mem_kb = None, 0
        while True:
            pid, status, usage = os.wait4(p.pid, os.WNOHANG)
            if pid:
                rc = -os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)
                mem_kb = int(usage.ru_maxrss)
                break
            if time.perf_counter() > deadline:
                timed_out = True
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _, status, usage = os.wait4(p.pid, 0)
                rc = -signal.SIGKILL
                mem_kb = int(usage.ru_maxrss)
                break
            time.sleep(0.005)
        p.returncode = rc
        for t in threads:
            t.join(timeout=1)
        elapsed = int((time.perf_counter() - start) * 1000)
        out, err = b"".join(out_chunks), b"".join(err_chunks)
        res = ExecResult(stdout=out[:limits.output_bytes].decode(errors="replace"),
                         stderr=err[:8000].decode(errors="replace"), exit_code=rc,
                         runtime_ms=elapsed, memory_kb=mem_kb)
        if compile_step:
            return res
        if timed_out or rc == -signal.SIGXCPU or elapsed > limits.time_ms:
            res.limit_exceeded = "time"
        elif rc == -signal.SIGXFSZ or len(out) > limits.output_bytes:
            res.limit_exceeded = "output"
        elif "MemoryError" in res.stderr or "bad_alloc" in res.stderr or rc == -signal.SIGKILL:
            res.limit_exceeded = "memory"
        return res

    def remove(self, box):
        shutil.rmtree(box, ignore_errors=True)


# ----- ILanguageConfig / ILanguageRegistry -----
class LanguageConfig:
    def __init__(self, row: m.Language):
        self.key, self.name, self.file_name = row.key, row.name, row.file_name
        self.compile_cmd, self.run_cmd = row.compile_cmd, row.run_cmd

    def needs_compile(self) -> bool:
        return bool(self.compile_cmd)


class LanguageRegistry:
    @staticmethod
    def load_config_file(db: Session):
        """Adds languages listed in languages.json without code changes (21.4)."""
        if not LANG_CONFIG_FILE.exists():
            return
        for item in json.loads(LANG_CONFIG_FILE.read_text()):
            if not db.scalar(select(m.Language).where(m.Language.key == item["key"])):
                db.add(m.Language(**item))
        db.commit()

    @staticmethod
    def get(db: Session, key: str) -> LanguageConfig | None:
        row = db.scalar(select(m.Language).where(m.Language.key == key, m.Language.enabled.is_(True)))
        return LanguageConfig(row) if row else None

    @staticmethod
    def enabled_keys(db: Session) -> list[str]:
        return [r.key for r in db.scalars(select(m.Language).where(m.Language.enabled.is_(True)))]


class ContainerManager:
    def __init__(self, runtime: IContainerRuntime):
        self.runtime = runtime


class RunManager:
    """ISandboxService.run() - compile once (C++ only), run every test, always destroy the box."""

    def __init__(self, containers: ContainerManager):
        self.containers = containers

    def run(self, lang: LanguageConfig, code: str, inputs: list[str], limits: RunLimits) -> RunOutcome:
        rt = self.containers.runtime
        box = rt.create()
        outcome = RunOutcome()
        try:
            src = Path(box, lang.file_name)
            src.write_text(code)
            if os.getuid() == 0:
                os.chown(src, SANDBOX_UID, SANDBOX_UID)
            if lang.needs_compile():
                c = rt.exec(box, lang.compile_cmd, "", limits, compile_step=True)
                if c.exit_code != 0:
                    outcome.compile_error = (c.stderr or c.stdout or "Compilation failed")[:4000]
                    return outcome
            for stdin in inputs:
                outcome.results.append(rt.exec(box, lang.run_cmd, stdin, limits))
            return outcome
        finally:
            rt.remove(box)


sandbox = RunManager(ContainerManager(ProcessRuntime(LimitManager())))
