"""Dashboard login (auth_service.py), under /auth.

Register → confirmation email → its link (``/confirm?token=``) is renewed into a
sign-in; sign in with email and password once confirmed; ``send-login-email`` sends
the confirmation again, or a password reset link (``/reset_pass?token=``) to a
confirmed account. Send the token as ``Authorization: Bearer <token>``.
"""

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...database import get_db
from ...models import User
from ...services import auth_service
from ...services.auth_service import AuthError
from .ai_planning import limiter

router = APIRouter()


class RegisterIn(BaseModel):
    name: str
    email: str
    handle: str
    password: str


class SignInIn(BaseModel):
    email: str
    password: str


class EmailIn(BaseModel):
    email: str


class TokenIn(BaseModel):
    token: str


class UserPatch(BaseModel):
    name: Optional[str] = None
    password: Optional[str] = None


def _fail(e: AuthError):
    raise HTTPException(status_code=e.status, detail=e.args[0])


def current_user(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> User:
    """The signed-in user (``Authorization: Bearer <token>``), else 401."""
    scheme, _, token = (authorization or "").partition(" ")
    user = auth_service.user_for_token(db, token) if scheme.lower() == "bearer" else None
    if user is None or not user.confirmed:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


@router.post("/register", status_code=201)
@limiter.limit("10/minute")
def register(request: Request, body: RegisterIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    try:
        user = auth_service.register(db, body.name, body.email, body.handle, body.password)
    except AuthError as e:
        _fail(e)
    email_sent = False
    if not user.confirmed:
        mail = auth_service.login_email(db, user.email)
        if mail:
            background.add_task(auth_service.send_mail, mail)
            email_sent = True
    return {"user": auth_service.as_dict(user), "email_sent": email_sent}


@router.post("/signin")
@limiter.limit("10/minute")
def sign_in(request: Request, body: SignInIn, db: Session = Depends(get_db)):
    try:
        user, token = auth_service.sign_in(db, body.email, body.password)
    except AuthError as e:
        _fail(e)
    return {"token": token, "user": auth_service.as_dict(user)}


@router.post("/send-login-email")
@limiter.limit("5/minute")
def send_login_email(request: Request, body: EmailIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Confirmation (not yet confirmed) or password reset (confirmed). Says "sent" for
    unknown addresses too, so it doesn't tell who has an account."""
    try:
        mail = auth_service.login_email(db, body.email)
    except AuthError as e:
        _fail(e)
    if mail:
        background.add_task(auth_service.send_mail, mail)
    return {"sent": True}


@router.post("/renew")
def renew(body: TokenIn, db: Session = Depends(get_db)):
    """A fresh sign-in for a valid token, an email link's included (which confirms
    the account)."""
    try:
        user, token = auth_service.renew(db, body.token)
    except AuthError as e:
        _fail(e)
    return {"token": token, "user": auth_service.as_dict(user)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return auth_service.as_dict(user)


@router.patch("/me")
def update_me(body: UserPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return auth_service.as_dict(auth_service.update_user(db, user, body.name, body.password))
    except AuthError as e:
        _fail(e)
