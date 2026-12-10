from app.models.agent import Agent
from app.models.knowledge import AgentKnowledgeBind, KnowledgeBase
from app.models.model_config import ModelConfig
from app.models.skill import Skill, SkillAgentBind, SkillUsageLog
from app.services import chat_service

NOW = "2026-01-01 00:00:00"


def _seed_model(db) -> ModelConfig:
    model = ModelConfig(
        tenant_id=1,
        name="对话模型",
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


def _seed_agent(db, name: str, model_id: int, agent_type: str = "general") -> Agent:
    agent = Agent(
        tenant_id=1,
        name=name,
        agent_type=agent_type,
        description="",
        system_prompt="你是一个严谨的助手",
        model_id=model_id,
        temperature=0.3,
        max_tokens=512,
        config="{}",
        status=1,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(agent)
    db.commit()
    return agent


class FakeStream:
    def __init__(self):
        self.calls: list[list[dict]] = []
        self.models: list[str] = []

    def __call__(
        self,
        base_url,
        api_key,
        model_name,
        messages,
        *,
        max_tokens=1024,
        temperature=0.0,
        extra_headers=None,
        usage_out=None,
    ):
        self.calls.append(messages)
        self.models.append(model_name)
        step = len(self.calls)
        if usage_out is not None:
            usage_out.update({"prompt": 30, "completion": 10, "total": 40})
        reply = "第一步回复：差旅住宿标准。" if step == 1 else f"第{step}步回复：已核对上一步内容。"
        for chunk in (reply[:5], reply[5:]):
            yield chunk


def _create_session(client, headers, **payload):
    return client.post("/api/v1/chat/sessions", headers=headers, json=payload)


def test_chat_session_and_message_lifecycle(client, admin_headers, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    agent = _seed_agent(db, "知识检索助手", model.id)
    fake = FakeStream()
    monkeypatch.setattr(chat_service, "stream_chat", fake)

    created = _create_session(client, admin_headers, agent_id=agent.id)
    assert created.status_code == 200
    session = created.json()["data"]
    session_id = session["id"]
    assert session["target_type"] == "agent"
    assert session["target_name"] == "知识检索助手"
    assert session["title"] == "新对话"

    listed = client.get("/api/v1/chat/sessions", headers=admin_headers).json()["data"]
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == session_id

    sent = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers=admin_headers,
        json={"content": "北京差旅报销标准是多少？"},
    )
    assert sent.status_code == 200
    data = sent.json()["data"]
    assert data["user_message"]["content"] == "北京差旅报销标准是多少？"
    assert len(data["assistant_messages"]) == 1
    assistant = data["assistant_messages"][0]
    assert assistant["agent_name"] == "知识检索助手"
    assert "第一步回复" in assistant["content"]
    assert assistant["status"] == "success"
    assert assistant["token_usage"]["total"] == 40
    assert data["session"]["message_count"] == 2
    assert data["session"]["title"] == "北京差旅报销标准是多少？"

    detail = client.get(f"/api/v1/chat/sessions/{session_id}", headers=admin_headers).json()["data"]
    assert [message["role"] for message in detail["messages"]] == ["user", "assistant"]

    page = client.get(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers=admin_headers,
        params={"page": 1, "page_size": 1},
    ).json()["data"]
    assert page["total"] == 2
    assert len(page["items"]) == 1

    renamed = client.patch(
        f"/api/v1/chat/sessions/{session_id}",
        headers=admin_headers,
        json={"title": "差旅咨询"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["data"]["title"] == "差旅咨询"

    deleted = client.delete(f"/api/v1/chat/sessions/{session_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/chat/sessions/{session_id}", headers=admin_headers).status_code == 404


def test_chat_model_override(client, admin_headers, ctx, monkeypatch):
    db = ctx[1]
    default_model = _seed_model(db)
    override_model = _seed_model(db)
    override_model.name = "备用模型"
    override_model.model_name = "qwen2.5-coder"
    db.commit()
    agent = _seed_agent(db, "模型切换助手", default_model.id)
    fake = FakeStream()
    monkeypatch.setattr(chat_service, "stream_chat", fake)

    session_id = _create_session(client, admin_headers, agent_id=agent.id).json()["data"]["id"]
    overridden = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers=admin_headers,
        json={"content": "用备用模型回答", "model_id": override_model.id},
    )
    assert overridden.status_code == 200
    assert fake.models[-1] == "qwen2.5-coder"

    fallback = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers=admin_headers,
        json={"content": "用默认模型回答"},
    )
    assert fallback.status_code == 200
    assert fake.models[-1] == "qwen2.5"


def test_chat_sse_stream(client, admin_headers, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    agent = _seed_agent(db, "审批助手", model.id, agent_type="approval")
    monkeypatch.setattr(chat_service, "stream_chat", FakeStream())

    session_id = _create_session(client, admin_headers, agent_id=agent.id).json()["data"]["id"]
    response = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers={**admin_headers, "Accept": "text/event-stream"},
        json={"content": "请审批这笔报销"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    text = response.text
    assert "event: start" in text
    assert "event: step" in text
    assert "event: delta" in text
    assert "event: done" in text
    assert "第一步回复" in text


def test_chat_pipeline_and_skill_usage(client, admin_headers, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    retrieval = _seed_agent(db, "知识检索", model.id, agent_type="retrieval")
    approval = _seed_agent(db, "结果审批", model.id, agent_type="approval")
    skill = Skill(
        tenant_id=1,
        name="制度校验",
        description="校验制度引用",
        type="prompt",
        content="请核对引用来源是否完整。",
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
    db.add(
        SkillAgentBind(
            tenant_id=1,
            skill_id=skill.id,
            agent_id=retrieval.id,
            sort_order=1,
            enabled=1,
            created_at=NOW,
        )
    )
    db.commit()

    fake = FakeStream()
    monkeypatch.setattr(chat_service, "stream_chat", fake)

    pipeline = client.post(
        "/api/v1/pipelines",
        headers=admin_headers,
        json={
            "name": "检索审批",
            "node_config": [
                {"agent_id": retrieval.id, "name": "检索"},
                {"agent_id": approval.id, "name": "审批"},
            ],
        },
    ).json()["data"]

    session = _create_session(client, admin_headers, pipeline_id=pipeline["id"]).json()["data"]
    assert session["target_type"] == "pipeline"
    assert session["target_name"] == "检索审批"

    sent = client.post(
        f"/api/v1/chat/sessions/{session['id']}/messages",
        headers=admin_headers,
        json={"content": "上海出差住宿标准？"},
    )
    assert sent.status_code == 200
    data = sent.json()["data"]
    assert [item["agent_name"] for item in data["assistant_messages"]] == ["知识检索", "结果审批"]
    assert [item["step_index"] for item in data["assistant_messages"]] == [2, 3]
    assert "技能：制度校验" in fake.calls[0][0]["content"]
    assert any(
        message["role"] == "assistant" and "第一步回复" in message["content"]
        for message in fake.calls[1]
    )
    assert db.query(SkillUsageLog).filter(SkillUsageLog.skill_id == skill.id).count() == 1

    stopped = client.post(
        f"/api/v1/chat/sessions/{session['id']}/stop",
        headers=admin_headers,
        json={},
    )
    assert stopped.status_code == 200
    assert stopped.json()["data"]["stopped"] is False


def test_chat_ownership_and_permissions(client, admin_headers, user_headers, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    agent = _seed_agent(db, "个人助手", model.id)
    monkeypatch.setattr(chat_service, "stream_chat", FakeStream())

    admin_session = _create_session(client, admin_headers, agent_id=agent.id).json()["data"]["id"]
    assert client.get(f"/api/v1/chat/sessions/{admin_session}", headers=user_headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/chat/sessions/{admin_session}/messages",
            headers=user_headers,
            json={"content": "偷看"},
        ).status_code
        == 404
    )

    own = _create_session(client, user_headers, agent_id=agent.id)
    assert own.status_code == 200
    own_id = own.json()["data"]["id"]
    sent = client.post(
        f"/api/v1/chat/sessions/{own_id}/messages",
        headers=user_headers,
        json={"content": "普通用户提问"},
    )
    assert sent.status_code == 200
    assert len(sent.json()["data"]["assistant_messages"]) == 1

    empty = client.post(
        f"/api/v1/chat/sessions/{own_id}/messages",
        headers=user_headers,
        json={"content": "   "},
    )
    assert empty.status_code == 400

def test_chat_citations(client, admin_headers, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    agent = _seed_agent(db, "制度检索助手", model.id)
    kb = KnowledgeBase(
        tenant_id=1,
        name="制度库",
        description="",
        embedding_model="text-embedding-3-small",
        chunk_size=500,
        chunk_overlap=50,
        doc_count=1,
        status=1,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(kb)
    db.commit()
    db.add(
        AgentKnowledgeBind(
            tenant_id=1,
            agent_id=agent.id,
            knowledge_base_id=kb.id,
            created_at=NOW,
        )
    )
    db.commit()

    monkeypatch.setattr(
        chat_service.vector_store,
        "query_chunks",
        lambda *args, **kwargs: [
            {
                "id": "10:0",
                "content": "员工住宿标准：每晚上限 500 元。",
                "distance": 0.2,
                "metadata": {"file_id": 10, "file_name": "制度.txt", "chunk_index": 0},
            }
        ],
    )
    fake = FakeStream()
    monkeypatch.setattr(chat_service, "stream_chat", fake)

    session_id = _create_session(client, admin_headers, agent_id=agent.id).json()["data"]["id"]
    sent = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers=admin_headers,
        json={"content": "住宿标准是多少？"},
    )
    assert sent.status_code == 200
    assistant = sent.json()["data"]["assistant_messages"][0]
    assert assistant["citations"] == [
        {
            "knowledge_base_id": kb.id,
            "knowledge_base_name": "制度库",
            "file_id": 10,
            "file_name": "制度.txt",
            "chunk_index": 1,
            "snippet": "员工住宿标准：每晚上限 500 元。",
            "score": 0.8,
        }
    ]
    assert "[来源：制度.txt 第 1 段]" in fake.calls[0][0]["content"]

    detail = client.get(f"/api/v1/chat/sessions/{session_id}", headers=admin_headers).json()["data"]
    assert detail["messages"][-1]["citations"][0]["file_name"] == "制度.txt"

    sse = client.post(
        f"/api/v1/chat/sessions/{session_id}/messages",
        headers={**admin_headers, "Accept": "text/event-stream"},
        json={"content": "再确认一下"},
    )
    assert sse.status_code == 200
    assert "event: citations" in sse.text
    assert "制度.txt" in sse.text
