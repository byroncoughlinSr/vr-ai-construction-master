"""Dashboard login, after SenseCraft's: register → confirmation email → the link in it
signs you in; sign in with email and password once confirmed; "forgot password"
sends the same kind of link, which signs you in on the page that sets a new one.

Tokens are signed JWTs ``{"sub": user id, "exp"}`` (``AUTH_SECRET``). A sign-in token
lasts ``AUTH_TOKEN_HOURS``, the one in an email ``AUTH_EMAIL_TOKEN_MINUTES``; either can
be renewed (``renew``), which also confirms the account — that is how the email link
works. The first account is the admin and confirmed at once (no email).
"""

from __future__ import annotations

import re
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Optional

import bcrypt
import jwt
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..logging_config import get_logger
from ..models import User

logger = get_logger(__name__)

EMAIL_INTERVAL = timedelta(minutes=1)  # SenseCraft's "too soon"
MIN_PASSWORD = 8
NOT_CONFIRMED = "invalid confirmed / Cannot login until confirmed"
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_secret = settings.auth_secret or secrets.token_urlsafe(48)
if not settings.auth_secret:
    logger.warning("AUTH_SECRET is not set: sign-ins end when the backend restarts")


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw((password or "").encode(), hashed.encode())
    except ValueError:
        return False


def make_token(user: User, lifetime: Optional[timedelta] = None) -> str:
    lifetime = lifetime or timedelta(hours=settings.auth_token_hours)
    return jwt.encode({"sub": str(user.id), "exp": _now() + lifetime}, _secret, algorithm="HS256")


def user_for_token(db: Session, token: str) -> Optional[User]:
    """The user a valid, unexpired token is for, or None."""
    try:
        payload = jwt.decode(token or "", _secret, algorithms=["HS256"])
        return db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def as_dict(user: User) -> dict:
    return {
        "id": user.id, "name": user.name, "email": user.email, "handle": user.handle,
        "permissions": list(user.permissions or []), "confirmed": user.confirmed,
        "last_login": user.last_login.isoformat() if user.last_login else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(422, f"The password needs at least {MIN_PASSWORD} characters")


def register(db: Session, name: str, email: str, handle: str, password: str) -> User:
    """A new account. Everyone but the first user waits for their confirmation email."""
    name, handle, email = (name or "").strip(), (handle or "").strip(), normalize_email(email)
    if not name or not handle:
        raise AuthError(422, "Name and handle are required")
    if not _EMAIL_RE.match(email):
        raise AuthError(422, "Invalid email format")
    _check_password(password)
    if db.query(User).filter(User.email == email).first():
        raise AuthError(409, "An account with this email already exists.")
    if db.query(User).filter(func.lower(User.handle) == handle.lower()).first():
        raise AuthError(409, "That handle is taken.")
    first = db.query(User).count() == 0
    user = User(name=name, email=email, handle=handle, password_hash=hash_password(password),
                permissions=["admin"] if first else [], confirmed=first)
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info(f"👤 Registered {email}{' (first user: admin)' if first else ''}")
    return user


def sign_in(db: Session, email: str, password: str) -> tuple[User, str]:
    user = db.query(User).filter(User.email == normalize_email(email)).first()
    if user is None or not check_password(password, user.password_hash):
        raise AuthError(401, "Wrong email or password")
    if not user.confirmed:
        raise AuthError(403, NOT_CONFIRMED)
    user.last_login = _now()
    db.commit()
    return user, make_token(user)


def renew(db: Session, token: str) -> tuple[User, str]:
    """A fresh sign-in token for a valid one, the email link's included; it confirms
    the account."""
    user = user_for_token(db, token)
    if user is None:
        raise AuthError(401, "The link or sign-in has expired")
    user.confirmed = True
    user.last_login = _now()
    db.commit()
    return user, make_token(user)


def update_user(db: Session, user: User, name: Optional[str] = None, password: Optional[str] = None) -> User:
    if name is not None:
        if not name.strip():
            raise AuthError(422, "Name is required")
        user.name = name.strip()
    if password is not None:
        _check_password(password)
        user.password_hash = hash_password(password)
    db.commit()
    db.refresh(user)
    return user


def login_email(db: Session, email: str) -> Optional[dict]:
    """The login email for ``email``, SenseCraft's ``send_login_email``: a confirmation
    for an account not yet confirmed, a password reset for one that is. None for an
    unknown address (the caller says "sent" either way); ``AuthError(429)`` when one
    went to it less than a minute ago."""
    user = db.query(User).filter(User.email == normalize_email(email)).first()
    if user is None:
        return None
    sent = user.last_login_email_sent
    if sent is not None:
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=timezone.utc)
        if _now() - sent < EMAIL_INTERVAL:
            raise AuthError(429, "too soon")
    user.last_login_email_sent = _now()
    db.commit()
    kind = "reset_password" if user.confirmed else "confirm_account"
    token = make_token(user, timedelta(minutes=settings.auth_email_token_minutes))
    page = "reset_pass" if user.confirmed else "confirm"
    link = f"{settings.dashboard_url.rstrip('/')}/{page}?token={token}"
    fields = {"name": user.name, "email": user.email, "link": link}
    mail = {}
    for part in ("title", "text", "html"):
        template = getattr(settings, f"{kind}_mail_{part}")
        for key, value in fields.items():
            template = template.replace("{" + key + "}", value)
        mail[part] = template
    return {"kind": kind, "to_name": user.name, "to": user.email, "link": link, **mail}


def send_mail(mail: dict) -> None:
    """Send a ``login_email`` through ``SMTP_HOST`` (run in the background). Without a
    mail server the link goes to the log, so a sign-up still works on this machine."""
    if not settings.smtp_host:
        logger.warning(f"📧 No SMTP_HOST: {mail['kind']} link for {mail['to']}: {mail['link']}")
        return
    msg = EmailMessage()
    msg["Subject"] = mail["title"]
    msg["From"] = settings.mail_from or settings.smtp_username or f"vr-construction@{settings.smtp_host}"
    msg["To"] = f"{mail['to_name']} <{mail['to']}>"
    msg.set_content(mail["text"])
    msg.add_alternative(mail["html"], subtype="html")
    try:
        if settings.smtp_secure:
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ssl.create_default_context(),
                                      timeout=30)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30)
            server.ehlo()
            if server.has_extn("starttls"):
                server.starttls(context=ssl.create_default_context())
        with server:
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password or "")
            server.send_message(msg)
        logger.info(f"📧 Sent {mail['kind']} email to {mail['to']}")
    except (smtplib.SMTPException, OSError) as e:
        logger.error(f"❌ Error sending mail to {mail['to']}: {e}")
