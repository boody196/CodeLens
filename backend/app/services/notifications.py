"""SS11 Notification Management (FR22) and the IMailGateway to the external Email Service."""
import logging
import os
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage

from sqlalchemy.orm import Session

from .. import models as m

log = logging.getLogger("codelens.mail")


class IMailGateway(ABC):
    @abstractmethod
    def send(self, db: Session, to: str, subject: str, body: str) -> None: ...


class OutboxMailGateway(IMailGateway):
    """Stores every mail in the outbox table; also sends it by SMTP when SMTP_HOST is configured."""

    def send(self, db: Session, to: str, subject: str, body: str) -> None:
        delivered = False
        host = os.getenv("SMTP_HOST")
        if host:
            try:
                msg = EmailMessage()
                msg["From"] = os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "codelens@localhost"))
                msg["To"] = to
                msg["Subject"] = subject
                msg.set_content(body)
                with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as s:
                    s.starttls()
                    if os.getenv("SMTP_USER"):
                        s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
                    s.send_message(msg)
                delivered = True
            except Exception as exc:  # mail must never break the main flow
                log.warning("SMTP send failed: %s", exc)
        log.info("MAIL to=%s subject=%s", to, subject)
        db.add(m.EmailOutbox(to=to, subject=subject, body=body, delivered=delivered))


mail_gateway: IMailGateway = OutboxMailGateway()


class NotificationManager:
    """INotificationService. Respects each user's chosen notification types (22.4)."""

    @staticmethod
    def notify(db: Session, user: m.User, kind: str, message: str, link: str = "", force: bool = False):
        prefs = user.notify_prefs or {}
        if not force and kind in ("result", "reminder", "announcement") and prefs.get(kind) is False:
            return
        db.add(m.Notification(user_id=user.id, kind=kind, message=message, link=link))
        if prefs.get("email") or force:
            mail_gateway.send(db, user.email, f"CodeLens: {kind}", f"{message}\n\n{link}")

    @staticmethod
    def send_mail(db: Session, to: str, subject: str, body: str):
        mail_gateway.send(db, to, subject, body)
