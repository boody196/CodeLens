"""SS1 Identity Management (FR1, FR2): AuthManager, SessionManager, PasswordResetManager,
AccessManager and AccountManager, as in the PM2 Level 3 class diagram."""
import secrets
from abc import ABC, abstractmethod
from datetime import timedelta

import bcrypt
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from .notifications import NotificationManager
from .platform import AuditLogManager, SettingsManager

SESSION_TIMEOUT = timedelta(minutes=60)   # 1.2
LOCK_AFTER_FAILURES = 5                    # 1.4
LOCK_DURATION = timedelta(minutes=15)      # 1.4
ROLES = ("student", "instructor", "admin")  # 2.1


# ----- IPasswordHasher -----
class IPasswordHasher(ABC):
    @abstractmethod
    def hash(self, password: str) -> str: ...
    @abstractmethod
    def verify(self, password: str, hashed: str) -> bool: ...


class BCryptHasher(IPasswordHasher):
    def hash(self, password: str) -> str:
        return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()

    def verify(self, password: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode()[:72], hashed.encode())
        except ValueError:
            return False


# ----- ILockoutPolicy -----
class ILockoutPolicy(ABC):
    @abstractmethod
    def on_failure(self, user: m.User) -> None: ...
    @abstractmethod
    def is_locked(self, user: m.User) -> bool: ...


class FiveFailuresLockout(ILockoutPolicy):
    def on_failure(self, user: m.User) -> None:
        user.failed_logins += 1
        if user.failed_logins >= LOCK_AFTER_FAILURES:
            user.locked_until = m.now() + LOCK_DURATION
            user.failed_logins = 0

    def is_locked(self, user: m.User) -> bool:
        return user.locked_until is not None and user.locked_until > m.now()


hasher: IPasswordHasher = BCryptHasher()
lockout: ILockoutPolicy = FiveFailuresLockout()


class SessionManager:
    """ISession - 60-minute inactivity timeout (1.2)."""

    @staticmethod
    def open(db: Session, user: m.User) -> str:
        token = secrets.token_urlsafe(32)
        db.add(m.Session(token=token, user_id=user.id))
        return token

    @staticmethod
    def touch(db: Session, token: str) -> m.User | None:
        s = db.scalar(select(m.Session).where(m.Session.token == token))
        if not s or s.ended:
            return None
        if m.now() - s.last_seen > SESSION_TIMEOUT:
            s.ended = True
            db.commit()
            return None
        s.last_seen = m.now()
        db.commit()
        return s.user

    @staticmethod
    def close(db: Session, token: str):
        s = db.scalar(select(m.Session).where(m.Session.token == token))
        if s:
            s.ended = True


class AuthManager:
    """IAuth - register, log in, log out (FR1)."""

    @staticmethod
    def register(db: Session, email: str, name: str, password: str) -> m.User:
        email = email.strip().lower()
        domain = SettingsManager.get(db, "email_domain")
        if domain and not email.endswith("@" + domain):
            raise HTTPException(400, f"Please register with your university e-mail (@{domain}).")
        if len(password) < 8:
            raise HTTPException(400, "Password must have at least 8 characters.")
        if db.scalar(select(m.User).where(m.User.email == email)):
            raise HTTPException(409, "An account with this e-mail already exists.")
        user = m.User(email=email, name=name.strip(), password_hash=hasher.hash(password), role="student")
        db.add(user)
        db.flush()
        AuditLogManager.record(db, user, "register", email)
        return user

    @staticmethod
    def login(db: Session, email: str, password: str) -> tuple[m.User, str]:
        user = db.scalar(select(m.User).where(m.User.email == email.strip().lower()))
        if not user:
            raise HTTPException(401, "Unknown e-mail or wrong password.")
        if not user.active:
            raise HTTPException(403, "This account is deactivated.")
        if lockout.is_locked(user):
            mins = int((user.locked_until - m.now()).total_seconds() // 60) + 1
            raise HTTPException(423, f"Account locked after 5 failed attempts. Try again in {mins} min.")
        if not hasher.verify(password, user.password_hash):
            lockout.on_failure(user)
            AuditLogManager.record(db, user, "login_failed", email)
            db.commit()
            raise HTTPException(401, "Unknown e-mail or wrong password.")
        user.failed_logins = 0
        user.locked_until = None
        token = SessionManager.open(db, user)
        AuditLogManager.record(db, user, "login", "")
        db.commit()
        return user, token


class PasswordResetManager:
    """IPasswordReset - one-time e-mailed link (1.3)."""

    @staticmethod
    def request(db: Session, email: str, base_url: str):
        user = db.scalar(select(m.User).where(m.User.email == email.strip().lower()))
        if not user:
            return  # do not reveal whether the e-mail exists
        token = secrets.token_urlsafe(24)
        db.add(m.PasswordResetToken(token=token, user_id=user.id, expires_at=m.now() + timedelta(hours=1)))
        NotificationManager.send_mail(db, user.email, "CodeLens password reset",
                                      f"Open this link within 1 hour to set a new password:\n{base_url}/reset-password?token={token}")
        db.commit()

    @staticmethod
    def reset(db: Session, token: str, new_password: str):
        t = db.scalar(select(m.PasswordResetToken).where(m.PasswordResetToken.token == token))
        if not t or t.used or t.expires_at < m.now():
            raise HTTPException(400, "This reset link is invalid or has expired.")
        if len(new_password) < 8:
            raise HTTPException(400, "Password must have at least 8 characters.")
        user = db.get(m.User, t.user_id)
        user.password_hash = hasher.hash(new_password)
        user.failed_logins = 0
        user.locked_until = None
        t.used = True
        AuditLogManager.record(db, user, "password_reset", "")
        db.commit()


class AccountManager:
    """IProfile (2.4) and IAccountManagement (4.1, used by SS12)."""

    @staticmethod
    def update_profile(db: Session, user: m.User, name: str | None, current_pw: str | None, new_pw: str | None, prefs: dict | None):
        if name:
            user.name = name.strip()
        if new_pw:
            if not current_pw or not hasher.verify(current_pw, user.password_hash):
                raise HTTPException(400, "Current password is wrong.")
            if len(new_pw) < 8:
                raise HTTPException(400, "Password must have at least 8 characters.")
            user.password_hash = hasher.hash(new_pw)
        if prefs is not None:
            user.notify_prefs = {**(user.notify_prefs or {}), **prefs}
        db.commit()

    @staticmethod
    def create(db: Session, actor: m.User, email: str, name: str, role: str, password: str) -> m.User:
        if role not in ROLES:
            raise HTTPException(400, "Unknown role.")
        email = email.strip().lower()
        if db.scalar(select(m.User).where(m.User.email == email)):
            raise HTTPException(409, "An account with this e-mail already exists.")
        u = m.User(email=email, name=name, role=role, password_hash=hasher.hash(password))
        db.add(u)
        AuditLogManager.record(db, actor, "user_created", f"{email} as {role}")
        db.commit()
        return u

    @staticmethod
    def set_role(db: Session, actor: m.User, user: m.User, role: str):
        if role not in ROLES:
            raise HTTPException(400, "Unknown role.")
        old = user.role
        user.role = role
        AuditLogManager.record(db, actor, "role_changed", f"{user.email}: {old} -> {role}")
        db.commit()

    @staticmethod
    def set_active(db: Session, actor: m.User, user: m.User, active: bool):
        user.active = active
        if not active:
            for s in db.scalars(select(m.Session).where(m.Session.user_id == user.id, m.Session.ended.is_(False))):
                s.ended = True
        AuditLogManager.record(db, actor, "user_activated" if active else "user_deactivated", user.email)
        db.commit()


# ----- AccessManager: IAccessControl (2.2) as FastAPI dependencies -----
def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> m.User:
    token = authorization.removeprefix("Bearer ").strip()
    user = SessionManager.touch(db, token) if token else None
    if not user or not user.active:
        raise HTTPException(401, "Your session has ended. Please log in again.")
    return user


def require_role(*roles: str):
    def dep(user: m.User = Depends(current_user)) -> m.User:
        if user.role not in roles:
            raise HTTPException(403, "You do not have permission for this page.")
        return user
    return dep


student_only = require_role("student")
staff_only = require_role("instructor", "admin")
admin_only = require_role("admin")
