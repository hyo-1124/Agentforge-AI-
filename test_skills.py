from datetime import datetime, timedelta, timezone

from app.models.agent import Agent
from app.models.skill import Skill, SkillAgentBind, SkillUsageLog

NOW = "2026-01-01 00:00:00"


def _seed_agent(db, name="结果审批", agent_type="approval"):
    agent = Agent(
        tenant_id=1,
        name=name,
        agent_type=agent_type,
        description="",
        system_prompt="",
        model_id=None,
        temperature=0.5,
        max_tokens=1024,
        config="{}",
        status=1,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(agent)
    db.commit()
    return agent


def _payload(**overrides):
    payload = {
        "name": "结果审批",
        "description": "审批结果合规性",
        "type": "prompt",
        "content": "请检查以下内容是否符合制度：\n{{content}}",
        "schema": {"content": "待审批内容"},
        "config": {},
        "is_public": 0,
        "status": 1,
    }
    payload.update(overrides)
    return payload


def _create(client, headers, **overrides):
    return client.post("/api/v1/skills", headers=headers, json=_payload(**overrides))


def test_skill_lifecycle(client, admin_headers, ctx):
    db = ctx[1]
    created = _create(client, admin_headers)
    assert created.status_code == 200
    data = created.json()["data"]
    skill_id = data["id"]
    assert data["version"] == 1

    detail = client.get(f"/api/v1/skills/{skill_id}", headers=admin_headers).json()["data"]
    assert detail["name"] == "结果审批"
    assert detail["type"] == "prompt"
    assert detail["schema"] == {"content": "待审批内容"}
    assert detail["config"] == {}
    assert detail["version"] == 1
    assert detail["created_by_name"] == "admin"
    assert detail["bound_agent_count"] == 0
    assert detail["usage_stats"]["total"] == 0

    available = client.get("/api/v1/skills/available", headers=admin_headers).json()["data"]
    assert available == [
        {"id": skill_id, "name": "结果审批", "description": "审批结果合规性", "type": "prompt"}
    ]

    agent = _seed_agent(db)
    db.add(
        SkillAgentBind(
            tenant_id=1,
            skill_id=skill_id,
            agent_id=agent.id,
            sort_order=1,
            enabled=1,
            created_at=NOW,
        )
    )
    db.commit()

    listed = client.get("/api/v1/skills", headers=admin_headers, params={"keyword": "审批"}).json()["data"]
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["bound_agent_count"] == 1
    assert item["agent_count"] == 1
    assert item["usage_stats"]["total"] == 0
    assert item["usage_30d"] == 0

    updated = client.put(
        f"/api/v1/skills/{skill_id}",
        headers=admin_headers,
        json={"name": "结果审批2", "content": "请复核：{{content}}", "schema": {"content": "内容"}},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["version"] == 2
    detail = client.get(f"/api/v1/skills/{skill_id}", headers=admin_headers).json()["data"]
    assert detail["name"] == "结果审批2"
    assert detail["schema"] == {"content": "内容"}

    same_content = client.put(
        f"/api/v1/skills/{skill_id}",
        headers=admin_headers,
        json={"content": "请复核：{{content}}", "status": 0},
    )
    assert same_content.status_code == 200
    assert same_content.json()["data"]["version"] == 2
    assert client.get(f"/api/v1/skills/{skill_id}", headers=admin_headers).json()["data"]["status"] == 0

    db.add(
        SkillUsageLog(
            tenant_id=1,
            skill_id=skill_id,
            agent_id=agent.id,
            session_id=1,
            status="success",
            latency_ms=100,
            token_usage="{}",
            created_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        )
    )
    db.commit()

    removed = client.delete(f"/api/v1/skills/{skill_id}", headers=admin_headers)
    assert removed.status_code == 200
    assert client.get(f"/api/v1/skills/{skill_id}", headers=admin_headers).status_code == 404
    db.expire_all()
    assert db.query(Skill).count() == 0
    assert db.query(SkillAgentBind).count() == 0
    assert db.query(SkillUsageLog).count() == 0


def test_skill_validation_and_permissions(client, admin_headers, user_headers, ctx):
    assert _create(client, admin_headers).status_code == 200
    assert _create(client, admin_headers).status_code == 409
    assert _create(client, admin_headers, name="  ").status_code == 400
    assert _create(client, admin_headers, name="X" * 51).status_code == 400
    assert _create(client, admin_headers, name="空模板", content=" ").status_code == 400
    assert _create(client, admin_headers, name="长模板", content="a" * 5001).status_code == 400
    assert _create(client, admin_headers, name="HTTP", type="http").status_code == 400
    assert _create(client, admin_headers, name="坏状态", status=2).status_code == 400
    assert _create(client, admin_headers, name="坏公开", is_public=2).status_code == 400

    assert _create(client, user_headers, name="普通用户 Skill").status_code == 403
    assert client.get("/api/v1/skills", headers=user_headers).status_code == 200

    skill_id = client.get("/api/v1/skills", headers=admin_headers).json()["data"]["items"][0]["id"]
    assert client.put(
        f"/api/v1/skills/{skill_id}", headers=user_headers, json={"name": "越权"}
    ).status_code == 403
    assert client.delete(f"/api/v1/skills/{skill_id}", headers=user_headers).status_code == 403
    assert client.get(f"/api/v1/skills/{skill_id}/usage", headers=user_headers).status_code == 403

    assert client.get("/api/v1/skills/9999", headers=admin_headers).status_code == 404
    assert client.put(
        "/api/v1/skills/9999", headers=admin_headers, json={"name": "不存在"}
    ).status_code == 404
    assert client.delete("/api/v1/skills/9999", headers=admin_headers).status_code == 404
    assert client.get("/api/v1/skills/9999/usage", headers=admin_headers).status_code == 404


def test_skill_usage(client, admin_headers, ctx):
    db = ctx[1]
    skill_id = _create(client, admin_headers).json()["data"]["id"]
    agent_a = _seed_agent(db, name="结果审批")
    agent_b = _seed_agent(db, name="资料检索", agent_type="retrieval")

    today = datetime.now(timezone.utc).date()
    yesterday = today - timedelta(days=1)
    now_text = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    for agent_id, status, latency, created_at in (
        (agent_a.id, "success", 100, now_text),
        (agent_a.id, "failed", 200, now_text),
        (agent_b.id, "success", 300, f"{yesterday.isoformat()} 10:00:00"),
    ):
        db.add(
            SkillUsageLog(
                tenant_id=1,
                skill_id=skill_id,
                agent_id=agent_id,
                session_id=1,
                status=status,
                latency_ms=latency,
                token_usage="{}",
                error_msg="模型超时" if status == "failed" else "",
                created_at=created_at,
            )
        )
    db.commit()

    detail = client.get(f"/api/v1/skills/{skill_id}", headers=admin_headers).json()["data"]
    assert detail["usage_stats"]["total"] == 3
    assert detail["usage_stats"]["success_count"] == 2
    assert detail["usage_stats"]["failed_count"] == 1
    assert detail["usage_stats"]["success_rate"] == 66.7
    assert detail["usage_stats"]["avg_latency"] == 200

    resp = client.get(
        f"/api/v1/skills/{skill_id}/usage",
        headers=admin_headers,
        params={
            "start_date": (today - timedelta(days=6)).isoformat(),
            "end_date": today.isoformat(),
            "group_by": "day",
        },
    )
    assert resp.status_code == 200
    usage = resp.json()["data"]
    assert usage["total"] == 3
    assert usage["success"] == 2
    assert usage["failed"] == 1
    assert len(usage["trend"]) == 7
    assert usage["trend"][-1] == {"date": today.isoformat(), "label": today.isoformat()[5:], "count": 2}
    assert usage["by_agent"][0] == {
        "agent_id": agent_a.id,
        "agent_name": "结果审批",
        "name": "结果审批",
        "count": 2,
    }
    assert len(usage["recent"]) == 3
    assert usage["recent"][0]["agent_name"] in {"结果审批", "资料检索"}
    assert usage["recent"][0]["session_id"] == 1

    bad_range = client.get(
        f"/api/v1/skills/{skill_id}/usage",
        headers=admin_headers,
        params={"start_date": today.isoformat(), "end_date": yesterday.isoformat()},
    )
    assert bad_range.status_code == 400
    bad_group = client.get(
        f"/api/v1/skills/{skill_id}/usage",
        headers=admin_headers,
        params={"group_by": "week"},
    )
    assert bad_group.status_code == 400
