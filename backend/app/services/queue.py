"""SS5 Queue Management (FR10): TicketManager, DispatchManager, RetryManager and QueueStatsManager,
plus the WorkerManager of SS6 and the monitoring loop of SS12 (FR24).

Sandbox workers are threads inside the web process. The job is stored in the jobs table (D8) before
the ticket is returned, so no accepted submission is lost (NFR4); a restart puts running jobs back in
the queue."""
import logging
import threading
import time
import traceback
from abc import ABC, abstractmethod
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import IS_SQLITE, SERVERLESS, SessionLocal
from .assessment import GradingPolicyManager, ReferenceManager, TestCaseManager
from .feedback import TaggingManager
from .judging import COMPILE, JudgeManager
from .notifications import NotificationManager
from .platform import SettingsManager
from .sandbox import LanguageRegistry, RunLimits, sandbox

log = logging.getLogger("codelens.queue")
MAX_RETRIES = 2  # 10.3
_claim_lock = threading.Lock()
_wake = threading.Event()


# ----- IQueuePolicy -----
class IQueuePolicy(ABC):
    @abstractmethod
    def next(self, db: Session) -> m.Job | None: ...


class FifoPolicy(IQueuePolicy):
    """First in, first out (10.2)."""

    def next(self, db):
        stmt = select(m.Job).where(m.Job.status == "waiting").order_by(m.Job.enqueued_at, m.Job.id).limit(1)
        if not IS_SQLITE:
            stmt = stmt.with_for_update(skip_locked=True)
        return db.scalar(stmt)


class TicketManager:
    """IQueueService.enqueue - store the job first, then return the ticket and wake a worker (10.1)."""

    @staticmethod
    def enqueue(db: Session, sub: m.Submission) -> m.Job:
        job = m.Job(submission_id=sub.id)
        db.add(job)
        db.commit()
        if SERVERLESS:
            # No background workers on a serverless host: judge now, inside this request.
            inline = DispatchManager("inline-worker")
            job_id = inline.claim()
            if job_id is not None:
                inline.process(job_id)
        else:
            _wake.set()
        return job


def judge_submission(db: Session, sub: m.Submission):
    """Runs one submission on every test and stores verdicts, score and misconception tags."""
    a = sub.assignment
    lang = LanguageRegistry.get(db, sub.language)
    if not lang:
        raise RuntimeError(f"Language {sub.language} is not available")
    tests = TestCaseManager.list(db, a.id)
    for r in list(sub.results):
        db.delete(r)
    sub.results.clear()
    db.flush()
    outcome = sandbox.run(lang, sub.code, [t.input for t in tests], RunLimits(a.time_limit_ms, a.memory_mb))
    if outcome.compile_error is not None:
        sub.compile_output = outcome.compile_error
        for t in tests:
            sub.results.append(m.TestResult(test_id=t.id, verdict=COMPILE, stderr=""))
        verdicts = [COMPILE] * len(tests)
        sub.verdict = COMPILE
    else:
        sub.compile_output = ""
        verdicts = []
        for t, res in zip(tests, outcome.results):
            v = JudgeManager.verdict(res, t.expected_output)
            verdicts.append(v)
            sub.results.append(m.TestResult(test_id=t.id, verdict=v, stdout=res.stdout, stderr=res.stderr,
                                            exit_code=res.exit_code, runtime_ms=res.runtime_ms,
                                            memory_kb=res.memory_kb, limit_exceeded=res.limit_exceeded))
        sub.verdict = JudgeManager.overall(verdicts)
    raw = JudgeManager.raw_score(verdicts, [t.weight for t in tests]) if tests else 0.0
    sub.raw_score = raw
    sub.late_days = GradingPolicyManager.late_days(a, sub.created_at)
    sub.score = GradingPolicyManager.penalty(db, a).apply(raw, sub.late_days)  # 12.3
    db.flush()
    TaggingManager.classify(db, sub, ReferenceManager.code_lines(db, a.id))
    sub.status = "done"
    sub.finished_at = m.now()


class RetryManager:
    @staticmethod
    def on_crash(db: Session, job: m.Job, error: str):
        job.retries += 1
        job.error = error[-2000:]
        sub = db.get(m.Submission, job.submission_id)
        if job.retries <= MAX_RETRIES:
            job.status = "waiting"
            job.worker = ""
            if sub:
                sub.status = "queued"
        else:
            job.status = "failed"
            job.finished_at = m.now()
            if sub:
                sub.status = "failed"
                sub.verdict = "System Error"
        db.commit()


class QueueStatsManager:
    """IQueueStats - length() and averageWaitSeconds() for SS12 (24.2)."""

    @staticmethod
    def length(db: Session) -> int:
        return db.scalar(select(func.count()).select_from(m.Job).where(m.Job.status == "waiting")) or 0

    @staticmethod
    def average_wait_seconds(db: Session, window_minutes: int = 60) -> float:
        since = m.now() - timedelta(minutes=window_minutes)
        rows = db.execute(select(m.Job.enqueued_at, m.Job.started_at)
                          .where(m.Job.started_at.is_not(None), m.Job.enqueued_at >= since)).all()
        waits = [(s - e).total_seconds() for e, s in rows]
        waiting = db.scalars(select(m.Job.enqueued_at).where(m.Job.status == "waiting")).all()
        waits += [(m.now() - e).total_seconds() for e in waiting]
        return round(sum(waits) / len(waits), 2) if waits else 0.0


class DispatchManager:
    policy: IQueuePolicy = FifoPolicy()

    def __init__(self, name: str):
        self.name = name
        self.crash_requested = False

    def loop(self):
        log.info("worker %s started", self.name)
        while True:
            self.heartbeat("idle")
            if self.crash_requested:
                self.crash_requested = False
                raise SystemExit(f"{self.name} crashed (simulated)")
            _wake.wait(timeout=1.0)
            job_id = self.claim()
            if job_id is None:
                _wake.clear()
                continue
            self.process(job_id)

    def heartbeat(self, status: str, job_id: int | None = None, done: bool = False):
        with SessionLocal() as db:
            w = db.scalar(select(m.WorkerStatus).where(m.WorkerStatus.name == self.name))
            if not w:
                w = m.WorkerStatus(name=self.name)
                db.add(w)
            w.status, w.current_job, w.last_heartbeat = status, job_id, m.now()
            if done:
                w.jobs_done += 1
            db.commit()

    def claim(self) -> int | None:
        with _claim_lock, SessionLocal() as db:
            job = self.policy.next(db)
            if not job:
                return None
            job.status, job.worker, job.started_at = "running", self.name, m.now()
            sub = db.get(m.Submission, job.submission_id)
            if sub:
                sub.status = "running"
            db.commit()
            return job.id

    def process(self, job_id: int):
        self.heartbeat("busy", job_id)
        with SessionLocal() as db:
            job = db.get(m.Job, job_id)
            try:
                sub = db.get(m.Submission, job.submission_id)
                judge_submission(db, sub)
                job.status, job.finished_at = "done", m.now()
                NotificationManager.notify(db, sub.student, "result",
                                           f"Your submission #{sub.id} to \"{sub.assignment.title}\" is graded: {sub.verdict}, {sub.score:g}/100.",
                                           f"/submissions/{sub.id}")  # 22.1
                db.commit()
            except Exception:
                db.rollback()
                log.exception("job %s crashed", job_id)
                job = db.get(m.Job, job_id)
                RetryManager.on_crash(db, job, traceback.format_exc())
        self.heartbeat("idle", None, done=True)


class WorkerManager:
    """IWorkerControl - starts workers, restarts a crashed one (24.4)."""

    def __init__(self):
        self.workers: dict[str, tuple[DispatchManager, threading.Thread]] = {}
        self.started = False

    def _spawn(self, name: str):
        d = DispatchManager(name)

        def run():
            try:
                d.loop()
            except BaseException as exc:  # the worker died; the monitor will notice and restart it
                log.warning("worker %s stopped: %s", name, exc)
                with SessionLocal() as db:
                    w = db.scalar(select(m.WorkerStatus).where(m.WorkerStatus.name == name))
                    if w:
                        w.status = "down"
                        db.commit()

        t = threading.Thread(target=run, name=name, daemon=True)
        self.workers[name] = (d, t)
        t.start()

    def start(self):
        if self.started:
            return
        self.started = True
        with SessionLocal() as db:
            # NFR4: jobs that were running when the server stopped go back to the queue
            for job in db.scalars(select(m.Job).where(m.Job.status == "running")):
                job.status = "waiting"
            for sub in db.scalars(select(m.Submission).where(m.Submission.status == "running")):
                sub.status = "queued"
            db.commit()
            count = int(SettingsManager.get(db, "worker_count") or 2)
        for i in range(1, count + 1):
            self._spawn(f"worker-{i}")
        threading.Thread(target=self.monitor_loop, name="monitor", daemon=True).start()
        _wake.set()

    def crash(self, name: str):
        if name in self.workers:
            self.workers[name][0].crash_requested = True
            _wake.set()

    def restart(self, name: str, db: Session):
        w = db.scalar(select(m.WorkerStatus).where(m.WorkerStatus.name == name))
        if w:
            w.restarts += 1
            w.status = "idle"
            w.last_heartbeat = m.now()
        db.add(m.Alert(kind="worker_restarted", message=f"{name} was down and has been restarted automatically.", resolved=True))
        db.commit()
        self._spawn(name)

    def monitor_loop(self):
        last_reminder_check = 0.0
        while True:
            time.sleep(3)
            try:
                with SessionLocal() as db:
                    self.check(db)
                    if time.time() - last_reminder_check > 60:
                        last_reminder_check = time.time()
                        send_deadline_reminders(db)
            except Exception:
                log.exception("monitor failed")

    def check(self, db: Session):
        admins = db.scalars(select(m.User).where(m.User.role == "admin", m.User.active.is_(True))).all()
        for name, (_, t) in list(self.workers.items()):
            if not t.is_alive():
                msg = f"Sandbox worker {name} is down."
                db.add(m.Alert(kind="worker_down", message=msg))
                for a in admins:
                    NotificationManager.notify(db, a, "alert", msg + " Restarting it automatically.", "/admin/monitoring", force=True)  # 24.3
                db.commit()
                self.restart(name, db)  # 24.4
        limit = float(SettingsManager.get(db, "wait_alert_seconds") or 60)
        wait = QueueStatsManager.average_wait_seconds(db, 10)
        if wait > limit:
            recent = db.scalar(select(m.Alert).where(m.Alert.kind == "slow_queue", m.Alert.created_at > m.now() - timedelta(minutes=10)))
            if not recent:
                msg = f"Average waiting time is {wait:.0f} s (limit {limit:.0f} s)."
                db.add(m.Alert(kind="slow_queue", message=msg))
                for a in admins:
                    NotificationManager.notify(db, a, "alert", msg, "/admin/monitoring", force=True)
                db.commit()


def send_deadline_reminders(db: Session):
    """Remind every enrolled student 24 hours before a deadline (22.2)."""
    soon = m.now() + timedelta(hours=24)
    due = db.scalars(select(m.Assignment).where(m.Assignment.status == "published", m.Assignment.reminder_sent.is_(False),
                                                 m.Assignment.deadline <= soon, m.Assignment.deadline > m.now())).all()
    for a in due:
        for e in db.scalars(select(m.Enrollment).where(m.Enrollment.course_id == a.course_id, m.Enrollment.role == "student")):
            NotificationManager.notify(db, e.user, "reminder",
                                       f"Reminder: \"{a.title}\" is due on {a.deadline:%Y-%m-%d %H:%M} UTC.", f"/assignments/{a.id}")
        a.reminder_sent = True
    db.commit()


workers = WorkerManager()
