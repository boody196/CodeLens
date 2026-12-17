"""IAccount port: authentication (FR1) and profile (2.4, 22.4)."""
from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models as m
from ..db import get_db
from ..services.identity import (AccountManager, AuthManager, PasswordResetManager, SessionManager,
                                 current_user)
from ..services.platform import AuditLogManager, SettingsManager
from .common import user_json

router = APIRouter(prefix="/api", tags=["auth"])


class RegisterIn(BaseModel):
    email: str
    name: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class ForgotIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    token: str
    password: str


class ProfileIn(BaseModel):
    name: str | None = None
    current_password: str | None = None
    new_password: str | None = None
    notify_prefs: dict | None = None


@router.get("/public-config")
def public_config(db: Session = Depends(get_db)):
    return {"email_domain": SettingsManager.get(db, "email_domain")}


@router.post("/auth/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    user = AuthManager.register(db, body.email, body.name, body.password)
    token = SessionManager.open(db, user)
    db.commit()
    return {"token": token, "user": user_json(user)}


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user, token = AuthManager.login(db, body.email, body.password)
    return {"token": token, "user": user_json(user)}


@router.post("/auth/logout")
def logout(authorization: str = Header(default=""), db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    SessionManager.close(db, authorization.removeprefix("Bearer ").strip())
    AuditLogManager.record(db, user, "logout", "")
    db.commit()
    return {"ok": True}


@router.post("/auth/forgot")
def forgot(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    base = str(request.base_url).rstrip("/")
    origin = request.headers.get("origin") or base
    PasswordResetManager.request(db, body.email, origin)
    return {"ok": True, "message": "If the e-mail is registered, a reset link has been sent."}


@router.post("/auth/reset")
def reset(body: ResetIn, db: Session = Depends(get_db)):
    PasswordResetManager.reset(db, body.token, body.password)
    return {"ok": True}


@router.get("/me")
def me(user: m.User = Depends(current_user)):
    return user_json(user)


@router.put("/me")
def update_me(body: ProfileIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    AccountManager.update_profile(db, user, body.name, body.current_password, body.new_password, body.notify_prefs)
    return user_json(user)
