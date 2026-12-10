from app.models.agent import Agent
from app.models.model_config import ModelConfig

NOW = "2026-01-01 00:00:00"


def _seed_model(db) -> ModelConfig:
    model = ModelConfig(
        tenant_id=1,
        name="本地模型",
        provider="ollama",
        model_type="custom",
        model_name="qwen2.5",
        base_url="http://127.0.0.1:11434/v1",
        temperature=0.7,
        max_tokens=1024,
        top_p=1.0,
        config="{}",
        is_default=0,
        status=1,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(model)
    db.commit()
    return model


def _seed_agent(db, name: str, model_id: int, status: int = 1) -> Agent:
    agent = Agent(
        tenant_id=1,
        name=name,
        agent_type="general",
        description="",
        system_prompt="你是一个助手",
        model_id=model_id,
        temperature=0.5,
        max_tokens=512,
        config="{}",
        status=status,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(agent)
    db.commit()
    return agent


def _payload(nodes: list[dict], **overrides):
    payload = {
        "name": "检索审批流程",
        "description": "先检索再审批",
        "node_config": nodes,
        "status": 1,
    }
    payload.update(overrides)
    return payload


def test_pipeline_lifecycle(client, admin_headers, ctx):
    db = ctx[1]
    model = _seed_model(db)
    first = _seed_agent(db, "知识检索", model.id)
    second = _seed_agent(db, "结果审批", model.id)

    created = client.post(
        "/api/v1/pipelines",
        headers=admin_headers,
        json=_payload(
            [
                {"agent_id": first.id, "name": "检索节点"},
                {"agent_id": second.id, "name": ""},
            ]
        ),
    )
    assert created.status_code == 200
    pipeline_id = created.json()["data"]["id"]

    listed = client.get("/api/v1/pipelines", headers=admin_headers).json()["data"]
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["node_count"] == 2
    assert item["mode"] == "serial"
    assert item["created_by_name"] == "admin"
    assert [node["agent_name"] for node in item["node_config"]] == ["知识检索", "结果审批"]
    assert item["node_config"][0]["name"] == "检索节点"
    assert item["node_config"][1]["name"] == "结果审批"

    detail = client.get(f"/api/v1/pipelines/{pipeline_id}", headers=admin_headers).json()["data"]
    assert detail["description"] == "先检索再审批"

    duplicate = client.post(
        "/api/v1/pipelines",
        headers=admin_headers,
        json=_payload([{"agent_id": first.id, "name": ""}]),
    )
    assert duplicate.status_code == 409

    valid = client.post(
        f"/api/v1/pipelines/{pipeline_id}/validate", headers=admin_headers
    ).json()["data"]
    assert valid["valid"] is True
    assert valid["errors"] == []

    disabled = _seed_agent(db, "已停用助手", model.id, status=0)
    updated = client.put(
        f"/api/v1/pipelines/{pipeline_id}",
        headers=admin_headers,
        json={
            "node_config": [
                {"agent_id": first.id, "name": "检索节点"},
                {"agent_id": second.id, "name": ""},
                {"agent_id": disabled.id, "name": ""},
            ]
        },
    )
    assert updated.status_code == 400
    assert "已禁用" in updated.json()["message"]

    db.get(Agent, second.id).status = 0
    db.commit()
    invalid = client.post(
        f"/api/v1/pipelines/{pipeline_id}/validate", headers=admin_headers
    ).json()["data"]
    assert invalid["valid"] is False
    assert any("已禁用" in error["message"] for error in invalid["errors"])

    toggled = client.patch(
        f"/api/v1/pipelines/{pipeline_id}/status",
        headers=admin_headers,
        json={"status": 0},
    )
    assert toggled.status_code == 200
    assert toggled.json()["data"]["status"] == 0

    deleted = client.delete(f"/api/v1/pipelines/{pipeline_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/pipelines/{pipeline_id}", headers=admin_headers).status_code == 404


def test_pipeline_validation_errors(client, admin_headers, ctx):
    db = ctx[1]
    model = _seed_model(db)
    agent = _seed_agent(db, "通用助手", model.id)

    empty = client.post("/api/v1/pipelines", headers=admin_headers, json=_payload([]))
    assert empty.status_code == 400
    assert "至少添加一个" in empty.json()["message"]

    too_many = client.post(
        "/api/v1/pipelines",
        headers=admin_headers,
        json=_payload([{"agent_id": agent.id, "name": ""} for _ in range(11)]),
    )
    assert too_many.status_code == 400
    assert "不能超过" in too_many.json()["message"]

    missing = client.post(
        "/api/v1/pipelines",
        headers=admin_headers,
        json=_payload([{"agent_id": 9999, "name": ""}]),
    )
    assert missing.status_code == 400
    assert "不存在" in missing.json()["message"]

    disabled = _seed_agent(db, "停用助手", model.id, status=0)
    blocked = client.post(
        "/api/v1/pipelines",
        headers=admin_headers,
        json=_payload([{"agent_id": disabled.id, "name": ""}]),
    )
    assert blocked.status_code == 400
    assert "已禁用" in blocked.json()["message"]


def test_pipeline_permissions(client, admin_headers, user_headers, ctx):
    db = ctx[1]
    model = _seed_model(db)
    agent = _seed_agent(db, "普通助手", model.id)
    payload = _payload([{"agent_id": agent.id, "name": ""}])

    created = client.post("/api/v1/pipelines", headers=admin_headers, json=payload)
    pipeline_id = created.json()["data"]["id"]

    assert client.get("/api/v1/pipelines", headers=user_headers).status_code == 200
    denied = client.post("/api/v1/pipelines", headers=user_headers, json=payload)
    assert denied.status_code == 403
    assert client.delete(f"/api/v1/pipelines/{pipeline_id}", headers=user_headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/pipelines/{pipeline_id}/status",
            headers=user_headers,
            json={"status": 0},
        ).status_code
        == 403
    )
