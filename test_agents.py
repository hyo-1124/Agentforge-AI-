import json

from app.core.crypto import encrypt_secret
from app.models.agent import Agent
from app.models.knowledge import KnowledgeBase
from app.models.model_config import ModelConfig
from app.models.pipeline import AgentPipeline
from app.models.skill import Skill
from app.services import model_service

NOW = "2026-01-01 00:00:00"


def _seed_model(db, name="GPT-4o", status=1, api_key="sk-secret-123456", provider="openai"):
    model = ModelConfig(
        tenant_id=1,
        name=name,
        provider=provider,
        model_type="general",
        model_name="gpt-4o",
        base_url="https://api.openai.com/v1",
        api_key_encrypted=encrypt_secret(api_key) if api_key else None,
        api_key_hint="sk-****3456" if api_key else "",
        temperature=0.7,
        max_tokens=2048,
        top_p=1.0,
        config="{}",
        is_default=1,
        status=status,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(model)
    db.commit()
    return model


def _seed_knowledge(db, name="制度库"):
    kb = KnowledgeBase(
        tenant_id=1,
        name=name,
        description="",
        embedding_model="text-embedding-3-small",
        chunk_size=500,
        chunk_overlap=50,
        doc_count=0,
        status=1,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(kb)
    db.commit()
    return kb


def _seed_skill(db, name="查制度"):
    skill = Skill(
        tenant_id=1,
        name=name,
        description="查询制度",
        type="prompt",
        content="",
        schema="{}",
        config="{}",
        version=1,
        is_public=0,
        status=1,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(skill)
    db.commit()
    return skill


def _payload(model_id, **overrides):
    payload = {
        "name": "知识检索助手",
        "agent_type": "retrieval",
        "description": "基于知识库回答问题",
        "system_prompt": "你是企业知识助手，请依据资料回答。",
        "model_id": model_id,
        "temperature": 0.5,
        "max_tokens": 1024,
        "knowledge_base_ids": [],
        "skill_ids": [],
        "status": 1,
    }
    payload.update(overrides)
    return payload


def _create(client, headers, model_id, **overrides):
    return client.post("/api/v1/agents", headers=headers, json=_payload(model_id, **overrides))


def test_agent_lifecycle(client, admin_headers, ctx):
    db = ctx[1]
    model = _seed_model(db)
    kb = _seed_knowledge(db)
    skill = _seed_skill(db)

    created = _create(client, admin_headers, model.id, knowledge_base_ids=[kb.id], skill_ids=[skill.id])
    assert created.status_code == 200
    agent_id = created.json()["data"]["id"]

    detail = client.get(f"/api/v1/agents/{agent_id}", headers=admin_headers).json()["data"]
    assert detail["name"] == "知识检索助手"
    assert detail["system_prompt"] == "你是企业知识助手，请依据资料回答。"
    assert detail["model"] == {"id": model.id, "name": "GPT-4o", "model_name": "gpt-4o"}
    assert detail["knowledge_base_ids"] == [kb.id]
    assert detail["skill_ids"] == [skill.id]
    assert detail["knowledge_bases"] == [{"id": kb.id, "name": "制度库"}]
    assert detail["skills"][0]["name"] == "查制度"

    listed = client.get("/api/v1/agents", headers=admin_headers, params={"keyword": "检索"}).json()["data"]
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["knowledge_base_count"] == 1
    assert item["skill_count"] == 1
    assert item["knowledge_base_ids"] == [kb.id]
    assert item["skill_ids"] == [skill.id]
    assert item["model"]["name"] == "GPT-4o"

    updated = client.put(
        f"/api/v1/agents/{agent_id}",
        headers=admin_headers,
        json={"name": "制度助手", "temperature": 0.9, "knowledge_base_ids": [], "skill_ids": []},
    )
    assert updated.status_code == 200
    after = client.get(f"/api/v1/agents/{agent_id}", headers=admin_headers).json()["data"]
    assert after["name"] == "制度助手"
    assert after["temperature"] == 0.9
    assert after["knowledge_base_ids"] == []
    assert after["skill_ids"] == []

    rebound = client.put(
        f"/api/v1/agents/{agent_id}/knowledge-bases",
        headers=admin_headers,
        json={"knowledge_base_ids": [kb.id]},
    )
    assert rebound.status_code == 200
    assert rebound.json()["data"]["knowledge_base_ids"] == [kb.id]

    skills = client.put(
        f"/api/v1/agents/{agent_id}/skills",
        headers=admin_headers,
        json={"items": [{"skill_id": skill.id, "sort_order": 3, "enabled": 0}]},
    )
    assert skills.status_code == 200
    assert skills.json()["data"]["skill_ids"] == [skill.id]
    assert skills.json()["data"]["items"][0]["enabled"] == 0

    removed = client.delete(f"/api/v1/agents/{agent_id}", headers=admin_headers)
    assert removed.status_code == 200
    assert client.get(f"/api/v1/agents/{agent_id}", headers=admin_headers).status_code == 404
    db.expire_all()
    assert db.query(Agent).count() == 0


def test_agent_validation(client, admin_headers, ctx):
    db = ctx[1]
    model = _seed_model(db)
    disabled = _seed_model(db, name="Disabled", status=0)
    kb = _seed_knowledge(db)
    skill = _seed_skill(db)

    assert _create(client, admin_headers, model.id).status_code == 200
    assert _create(client, admin_headers, model.id).status_code == 409
    assert _create(client, admin_headers, model.id, name="X", agent_type="unknown").status_code == 400
    assert _create(client, admin_headers, model.id, name="Y", system_prompt=" ").status_code == 400
    assert _create(client, admin_headers, 999, name="Z").status_code == 400
    assert _create(client, admin_headers, disabled.id, name="D").status_code == 400
    assert _create(client, admin_headers, model.id, name="K", knowledge_base_ids=[kb.id, 999]).status_code == 400
    assert _create(client, admin_headers, model.id, name="S", skill_ids=[skill.id, 999]).status_code == 400


def test_agent_ownership(client, admin_headers, user_headers, ctx):
    db = ctx[1]
    model = _seed_model(db)

    admin_created = _create(client, admin_headers, model.id).json()["data"]["id"]
    assert client.get(f"/api/v1/agents/{admin_created}", headers=user_headers).status_code == 200
    assert client.put(f"/api/v1/agents/{admin_created}", headers=user_headers, json={"name": "越权"}).status_code == 403
    assert client.delete(f"/api/v1/agents/{admin_created}", headers=user_headers).status_code == 403

    own = _create(client, user_headers, model.id, name="我的助手")
    assert own.status_code == 200
    own_id = own.json()["data"]["id"]
    assert client.put(f"/api/v1/agents/{own_id}", headers=user_headers, json={"name": "我的助手2"}).status_code == 200
    assert client.delete(f"/api/v1/agents/{own_id}", headers=user_headers).status_code == 200


def test_agent_delete_blocked_by_pipeline(client, admin_headers, ctx):
    db = ctx[1]
    model = _seed_model(db)
    agent_id = _create(client, admin_headers, model.id).json()["data"]["id"]
    db.add(
        AgentPipeline(
            tenant_id=1,
            name="串行流程",
            description="",
            mode="serial",
            node_config=json.dumps([{"order": 1, "agent_id": agent_id, "name": "检索"}]),
            status=1,
            created_by=1,
            created_at=NOW,
            updated_at=NOW,
        )
    )
    db.commit()

    blocked = client.delete(f"/api/v1/agents/{agent_id}", headers=admin_headers)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == 40900

    db.query(AgentPipeline).delete()
    db.commit()
    assert client.delete(f"/api/v1/agents/{agent_id}", headers=admin_headers).status_code == 200


class _FakeResponse:
    status_code = 200
    text = ""

    def json(self):
        return {
            "choices": [{"message": {"content": "差旅住宿标准为每晚 500 元。"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }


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
        return _FakeResponse()


def test_agent_test_endpoint(client, admin_headers, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    agent_id = _create(client, admin_headers, model.id).json()["data"]["id"]
    monkeypatch.setattr(model_service.httpx, "Client", _FakeClient)

    resp = client.post(
        f"/api/v1/agents/{agent_id}/test",
        headers=admin_headers,
        json={"content": "住宿报销标准是多少？"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["content"] == "差旅住宿标准为每晚 500 元。"
    assert data["token_usage"]["total"] == 120
    assert data["latency_ms"] >= 0

    body = _FakeClient.captured["json"]
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1] == {"role": "user", "content": "住宿报销标准是多少？"}
    assert _FakeClient.captured["headers"]["Authorization"] == "Bearer sk-secret-123456"


def test_agent_test_requires_model_key(client, admin_headers, ctx):
    db = ctx[1]
    model = _seed_model(db, api_key=None)
    agent_id = _create(client, admin_headers, model.id).json()["data"]["id"]

    resp = client.post(f"/api/v1/agents/{agent_id}/test", headers=admin_headers, json={"content": "你好"})
    assert resp.status_code == 400
    assert resp.json()["code"] == 60001

def test_agent_templates(client, admin_headers):
    rows = client.get("/api/v1/agents/templates", headers=admin_headers).json()["data"]
    assert len(rows) >= 3
    codes = {row["code"] for row in rows}
    assert {"policy_qa", "contract_approval", "meeting_notes"} <= codes
    assert all(row["system_prompt"] for row in rows)
