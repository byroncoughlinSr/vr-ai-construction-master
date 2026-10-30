"""Dashboard login: register, the confirmation email's link, sign in, password reset
(no mail is sent: ``send_mail`` is replaced)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.ai_planning import limiter
from app.database import Base, get_db
from app.main import app
from app.models import User
from app.services import auth_service

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_database():
    app.dependency_overrides[get_db] = override_get_db
    limiter.enabled = False
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    limiter.enabled = True
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr(auth_service, "send_mail", sent.append)
    return sent


def _register(email="ada@example.com", handle="ada", password="hunter2hunter2", name="Ada Lovelace"):
    return client.post("/api/v1/auth/register",
                       json={"name": name, "email": email, "handle": handle, "password": password})


def _token(link: str) -> str:
    return link.split("token=", 1)[1]


def _allow_next_email(email: str):
    db = TestingSessionLocal()
    user = db.query(User).filter(User.email == email).one()
    user.last_login_email_sent = datetime.now(timezone.utc) - timedelta(minutes=2)
    db.commit()
    db.close()


def test_first_user_is_the_confirmed_admin_and_gets_no_email(mails):
    r = _register(email="Owner@Example.com")
    assert r.status_code == 201
    user = r.json()["user"]
    assert user["email"] == "owner@example.com"
    assert user["confirmed"] and user["permissions"] == ["admin"]
    assert r.json()["email_sent"] is False and mails == []
    r = client.post("/api/v1/auth/signin", json={"email": "OWNER@example.com", "password": "hunter2hunter2"})
    assert r.status_code == 200
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.status_code == 200 and me.json()["handle"] == "ada"
    db = TestingSessionLocal()
    assert db.query(User).one().password_hash != "hunter2hunter2"
    db.close()


def test_new_user_signs_in_only_after_the_confirmation_link(mails):
    _register(email="owner@example.com", handle="owner")
    r = _register()
    assert r.status_code == 201 and r.json()["email_sent"] is True
    assert r.json()["user"]["confirmed"] is False and r.json()["user"]["permissions"] == []
    [mail] = mails
    assert mail["kind"] == "confirm_account" and mail["to"] == "ada@example.com"
    assert "/confirm?token=" in mail["link"]
    assert "Ada Lovelace" in mail["text"] and mail["link"] in mail["html"]
    assert "VR Construction" in mail["title"]

    r = client.post("/api/v1/auth/signin", json={"email": "ada@example.com", "password": "hunter2hunter2"})
    assert r.status_code == 403 and r.json()["detail"] == auth_service.NOT_CONFIRMED

    r = client.post("/api/v1/auth/renew", json={"token": _token(mail["link"])})
    assert r.status_code == 200 and r.json()["user"]["confirmed"] is True
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
    r = client.post("/api/v1/auth/signin", json={"email": "ada@example.com", "password": "hunter2hunter2"})
    assert r.status_code == 200


def test_resend_is_limited_to_one_a_minute_and_quiet_about_unknown_addresses(mails):
    _register(email="owner@example.com", handle="owner")
    _register()
    r = client.post("/api/v1/auth/send-login-email", json={"email": "ada@example.com"})
    assert r.status_code == 429 and r.json()["detail"] == "too soon"
    _allow_next_email("ada@example.com")
    assert client.post("/api/v1/auth/send-login-email", json={"email": "ada@example.com"}).status_code == 200
    assert [m["kind"] for m in mails] == ["confirm_account", "confirm_account"]
    r = client.post("/api/v1/auth/send-login-email", json={"email": "nobody@example.com"})
    assert r.status_code == 200 and r.json() == {"sent": True} and len(mails) == 2


def test_forgot_password_sends_a_reset_link_that_lets_you_set_a_new_one(mails):
    _register()
    r = client.post("/api/v1/auth/send-login-email", json={"email": "ada@example.com"})
    assert r.status_code == 200
    [mail] = mails
    assert mail["kind"] == "reset_password" and "/reset_pass?token=" in mail["link"]
    token = client.post("/api/v1/auth/renew", json={"token": _token(mail["link"])}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    assert client.patch("/api/v1/auth/me", json={"password": "short"}, headers=auth).status_code == 422
    assert client.patch("/api/v1/auth/me", json={"password": "a new password"}, headers=auth).status_code == 200
    assert client.post("/api/v1/auth/signin",
                       json={"email": "ada@example.com", "password": "hunter2hunter2"}).status_code == 401
    assert client.post("/api/v1/auth/signin",
                       json={"email": "ada@example.com", "password": "a new password"}).status_code == 200


def test_bad_input_duplicates_and_bad_tokens(mails):
    assert _register(email="not-an-email").status_code == 422
    assert _register(password="short").status_code == 422
    assert _register(name=" ").status_code == 422
    assert _register().status_code == 201
    r = _register(handle="other")
    assert r.status_code == 409 and "email" in r.json()["detail"]
    assert _register(email="b@example.com", handle="ADA").status_code == 409
    assert client.post("/api/v1/auth/signin", json={"email": "ada@example.com", "password": "wrong"}).status_code == 401
    assert client.post("/api/v1/auth/signin", json={"email": "who@example.com", "password": "x"}).status_code == 401
    assert client.post("/api/v1/auth/renew", json={"token": "garbage"}).status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_an_expired_link_does_not_sign_in(mails):
    _register()
    db = TestingSessionLocal()
    user = db.query(User).one()
    old = auth_service.make_token(user, timedelta(seconds=-5))
    db.close()
    assert client.post("/api/v1/auth/renew", json={"token": old}).status_code == 401


def test_without_a_mail_server_the_link_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(auth_service.settings, "smtp_host", None)
    auth_service.send_mail({"kind": "confirm_account", "to": "a@b.co", "link": "http://x/confirm?token=t"})
    assert "http://x/confirm?token=t" in caplog.text
