from sqlalchemy import func

from app.core.email_code_store import send_code
from app.core.security import verify_password
from app.models.auth import OperationLog, User


def _patch_captcha(monkeypatch):
    monkeypatch.setattr(
        "app.api.v1.endpoints.auth.verify_captcha", lambda *args, **kwargs: True
    )


def test_login_writes_operation_log(client, ctx, monkeypatch):
    db = ctx[1]
    _patch_captcha(monkeypatch)
    response = client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": "admin123",
            "captcha_id": "any",
            "captcha_code": "any",
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["access_token"]
    log = (
        db.query(OperationLog)
        .filter(OperationLog.action == "auth.login", OperationLog.user_id == 1)
        .first()
    )
    assert log is not None
    assert log.module == "auth"


def test_reset_password_with_email_code(client, ctx, monkeypatch):
    db = ctx[1]
    _patch_captcha(monkeypatch)
    code = send_code("admin@test.local", "reset", ttl=300)
    reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": "admin@test.local",
            "email_code": code,
            "new_password": "newpass123",
        },
    )
    assert reset.status_code == 200
    assert reset.json()["data"]["user_id"] == 1

    db.expire_all()
    admin = db.query(User).filter(User.id == 1).first()
    assert verify_password("newpass123", admin.password_hash)
    log = (
        db.query(OperationLog)
        .filter(OperationLog.action == "auth.reset_password")
        .first()
    )
    assert log is not None

    login = client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": "newpass123",
            "captcha_id": "any",
            "captcha_code": "any",
        },
    )
    assert login.status_code == 200

    wrong_code = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": "admin@test.local",
            "email_code": "000000",
            "new_password": "another123",
        },
    )
    assert wrong_code.status_code == 400
    assert wrong_code.json()["code"] == 40002

    weak = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": "admin@test.local",
            "email_code": "000000",
            "new_password": "short",
        },
    )
    assert weak.status_code == 400

    missing = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": "nobody@test.local",
            "email_code": "000000",
            "new_password": "another123",
        },
    )
    assert missing.status_code == 404


def test_register_writes_operation_log(client, ctx):
    db = ctx[1]
    code = send_code("carol@test.local", "register", ttl=300)
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "carol@test.local",
            "email_code": code,
            "username": "carol",
            "password": "carol12345",
            "nickname": "Carol",
        },
    )
    assert response.status_code == 200
    user_id = response.json()["data"]["user_id"]
    log = (
        db.query(OperationLog)
        .filter(OperationLog.action == "auth.register", OperationLog.user_id == user_id)
        .first()
    )
    assert log is not None
    assert db.query(func.count(OperationLog.id)).scalar() >= 1

def test_email_code_sends_via_smtp_when_configured(client, monkeypatch):
    sent = {}

    def fake_send(to, subject, body):
        sent.update({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr("app.api.v1.endpoints.auth.smtp_configured", lambda: True)
    monkeypatch.setattr("app.api.v1.endpoints.auth.send_email", fake_send)
    response = client.post(
        "/api/v1/auth/email-code",
        json={"email": "smtp@test.local", "scene": "register"},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert "debug_code" not in data
    assert sent["to"] == "smtp@test.local"
    assert "验证码" in sent["body"]
    assert "5 分钟" in sent["body"]

def test_forced_password_change_flow(client, ctx, user_headers):
    db = ctx[1]
    bob = db.query(User).filter(User.username == "bob").first()
    bob.must_change_password = 1
    db.commit()

    blocked = client.get("/api/v1/agents", headers=user_headers)
    assert blocked.status_code == 403
    assert blocked.json()["code"] == 40302

    wrong = client.post(
        "/api/v1/auth/change-password",
        headers=user_headers,
        json={"old_password": "wrong123", "new_password": "bob123456"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["code"] == 40004

    changed = client.post(
        "/api/v1/auth/change-password",
        headers=user_headers,
        json={"old_password": "bob12345", "new_password": "bob123456"},
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["must_change_password"] is False

    db.refresh(bob)
    assert bob.must_change_password == 0
    assert verify_password("bob123456", bob.password_hash)
    assert client.get("/api/v1/agents", headers=user_headers).status_code == 200

def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
