"""SS12 Platform Administration: audit log (IAuditLog), platform settings, statistics (FR4)."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m

DEFAULT_SETTINGS = {
    "default_time_limit_ms": "2000",
    "default_memory_mb": "256",
    "email_domain": "aiu.edu.eg",
    "max_code_kb": "100",
    "worker_count": "2",
    "wait_alert_seconds": "60",
}


class AuditLogManager:
    """IAuditLog - records logins, role changes and grade overrides (4.3)."""

    @staticmethod
    def record(db: Session, actor: m.User | None, action: str, detail: str = ""):
        db.add(m.AuditLog(actor_id=actor.id if actor else None,
                          actor_email=actor.email if actor else "", action=action, detail=detail))

    @staticmethod
    def search(db: Session, q: str = "", action: str = "", limit: int = 200):
        stmt = select(m.AuditLog).order_by(m.AuditLog.created_at.desc())
        if action:
            stmt = stmt.where(m.AuditLog.action == action)
        if q:
            like = f"%{q}%"
            stmt = stmt.where((m.AuditLog.detail.ilike(like)) | (m.AuditLog.actor_email.ilike(like)))
        return db.scalars(stmt.limit(limit)).all()


class SettingsManager:
    @staticmethod
    def get(db: Session, key: str) -> str:
        row = db.get(m.PlatformSetting, key)
        return row.value if row else DEFAULT_SETTINGS.get(key, "")

    @staticmethod
    def all(db: Session) -> dict:
        out = dict(DEFAULT_SETTINGS)
        for row in db.scalars(select(m.PlatformSetting)):
            out[row.key] = row.value
        return out

    @staticmethod
    def set(db: Session, key: str, value: str):
        row = db.get(m.PlatformSetting, key)
        if row:
            row.value = value
        else:
            db.add(m.PlatformSetting(key=key, value=value))


class StatisticsManager:
    """Submissions per day and active users per course (4.4)."""

    @staticmethod
    def submissions_per_day(db: Session, days: int = 14):
        since = m.now() - timedelta(days=days)
        rows = db.execute(select(m.Submission.created_at).where(m.Submission.created_at >= since)).scalars().all()
        counts: dict[str, int] = {}
        for i in range(days, -1, -1):
            counts[(m.now() - timedelta(days=i)).strftime("%Y-%m-%d")] = 0
        for r in rows:
            k = r.strftime("%Y-%m-%d")
            counts[k] = counts.get(k, 0) + 1
        return [{"day": k, "count": v} for k, v in counts.items()]

    @staticmethod
    def active_users_per_course(db: Session, days: int = 30):
        since = m.now() - timedelta(days=days)
        out = []
        for c in db.scalars(select(m.Course)):
            enrolled = db.scalar(select(func.count()).select_from(m.Enrollment).where(m.Enrollment.course_id == c.id)) or 0
            active = db.scalar(
                select(func.count(func.distinct(m.Submission.student_id)))
                .join(m.Assignment, m.Assignment.id == m.Submission.assignment_id)
                .where(m.Assignment.course_id == c.id, m.Submission.created_at >= since)) or 0
            out.append({"course": f"{c.code} {c.name}", "enrolled": enrolled, "active": active})
        return out
