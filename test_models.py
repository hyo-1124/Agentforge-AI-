from app.models.agent import Agent
from app.models.model_config import ModelConfig
from app.services import model_service


def _create(client, headers, **overrides):
    payload = {
        "name": "GPT-4o",
        "provider": "openai",
        "model_type": "general",
        "model_name": "gpt-4o",
        "base_url": "https://api.openai.com/v1",
        "api_key": "sk-secret-123456",
        "temperature": 0.7,
        "max_tokens": 2048,
        "top_p": 1.0,
        "config": {"timeout": 30},
        "is_default": 1,
        "status": 1,
    }
    payload.update(overrides)
    return client.post("/api/v1/models", headers=headers, json=payload)


def test_models_requires_permission(client, user_headers):
    resp = client.get("/api/v1/models", headers=user_headers)
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301


def test_model_lifecycle(client, admin_headers, ctx):
    db = ctx[1]
    created = _create(client, admin_headers)
    assert created.status_code == 200
    model_id = created.json()["data"]["id"]

    detail = client.get(f"/api/v1/models/{model_id}", headers=admin_headers).json()["data"]
    assert detail["name"] == "GPT-4o"
    assert detail["api_key_hint"] == "sk-****3456"
    assert "api_key" not in detail
    assert detail["config"] == {"timeout": 30}
    assert detail["is_default"] == 1

    assert client.get("/api/v1/models/available", headers=admin_headers).json()["data"][0]["id"] == model_id

    second = _create(client, admin_headers, name="Claude", provider="custom", model_name="claude-3", is_default=1)
    second_id = second.json()["data"]["id"]
    first_default = db.query(ModelConfig.is_default).filter(ModelConfig.id == model_id).scalar()
    assert first_default == 0

    listed = client.get("/api/v1/models", headers=admin_headers, params={"keyword": "cla"}).json()["data"]
    assert listed["total"] == 1
    assert listed["items"][0]["name"] == "Claude"

    updated = client.put(
        f"/api/v1/models/{model_id}",
        headers=admin_headers,
        json={"temperature": 1.2, "api_key": ""},
    )
    assert updated.status_code == 200
    after = client.get(f"/api/v1/models/{model_id}", headers=admin_headers).json()["data"]
    assert after["temperature"] == 1.2
    assert after["api_key_hint"] == "sk-****3456"

    default = client.patch(f"/api/v1/models/{model_id}/default", headers=admin_headers)
    assert default.status_code == 200
    db.expire_all()
    assert db.query(ModelConfig.is_default).filter(ModelConfig.id == second_id).scalar() == 0

    db.add(
        Agent(
            tenant_id=1,
            name="助理",
            agent_type="general",
            model_id=model_id,
            status=1,
            created_at="2026-01-01 00:00:00",
            updated_at="2026-01-01 00:00:00",
        )
    )
    db.commit()
    agent_id = db.query(Agent.id).filter(Agent.name == "助理").scalar()

    removed = client.delete(f"/api/v1/models/{model_id}", headers=admin_headers)
    assert removed.status_code == 200
    db.expire_all()
    assert db.query(Agent.model_id).filter(Agent.id == agent_id).scalar() is None
    assert client.get(f"/api/v1/models/{model_id}", headers=admin_headers).status_code == 404


def test_model_validation(client, admin_headers):
    duplicate = _create(client, admin_headers)
    assert duplicate.status_code == 200
    assert _create(client, admin_headers).status_code == 409
    assert _create(client, admin_headers, name="X", provider="unknown").status_code == 400
    assert _create(client, admin_headers, name="Y", temperature=3).status_code == 400
    assert _create(client, admin_headers, name="Z", top_p=-1).status_code == 400
    assert _create(client, admin_headers, name="W", base_url="ftp://example.com").status_code == 400


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class _FakeClient:
    captured = {}

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, headers=None, json=None):
        _FakeClient.captured = {"url": url, "headers": headers or {}, "json": json or {}}
        return _FakeResponse(payload={"choices": [{"message": {"content": "pong"}}]})


def test_model_test_uses_stored_key(client, admin_headers, monkeypatch):
    model_id = _create(client, admin_headers).json()["data"]["id"]
    monkeypatch.setattr(model_service.httpx, "Client", _FakeClient)

    resp = client.post("/api/v1/models/test", headers=admin_headers, json={"id": model_id})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["success"] is True
    assert data["reply_preview"] == "pong"
    assert data["model"] == "gpt-4o"
    assert _FakeClient.captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert _FakeClient.captured["headers"]["Authorization"] == "Bearer sk-secret-123456"


def test_model_test_unsaved_requires_key(client, admin_headers):
    resp = client.post(
        "/api/v1/models/test",
        headers=admin_headers,
        json={"provider": "openai", "model_name": "gpt-4o", "api_key": ""},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 60001


def test_model_test_upstream_error(client, admin_headers, monkeypatch):
    model_id = _create(client, admin_headers).json()["data"]["id"]

    class _ErrorClient(_FakeClient):
        def post(self, url, headers=None, json=None):
            return _FakeResponse(status_code=401, text="invalid api key")

    monkeypatch.setattr(model_service.httpx, "Client", _ErrorClient)
    resp = client.post(f"/api/v1/models/{model_id}/test", headers=admin_headers)
    assert resp.status_code == 400
    assert resp.json()["code"] == 60001
