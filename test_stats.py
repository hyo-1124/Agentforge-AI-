from datetime import datetime, timedelta, timezone

from app.core.deps import utcnow_str
from app.models.agent import Agent
from app.models.chat import ChatMessage, ChatSession
from app.models.knowledge import KnowledgeBase, KnowledgeFile
from app.models.model_config import ModelConfig

NOW = "2026-01-01 00:00:00"


def _seed(db):
    model = ModelConfig(
        tenant_id=1,
        name="统计模型",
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
    db.flush()

    admin_agent = Agent(
        tenant_id=1,
        name="管理员助手",
        agent_type="general",
        description="",
        system_prompt="",
        model_id=model.id,
        config="{}",
        status=1,
        created_by=1,
        created_at=NOW,
        updated_at=NOW,
    )
    user_agent = Agent(
        tenant_id=1,
        name="用户助手",
        agent_type="general",
        description="",
        system_prompt="",
        model_id=model.id,
        config="{}",
        status=1,
        created_by=2,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add_all([admin_agent, user_agent])

    kb = KnowledgeBase(
        tenant_id=1,
        name="制度库",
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
    db.flush()
    db.add(
        KnowledgeFile(
            tenant_id=1,
            knowledge_base_id=kb.id,
            original_name="制度.pdf",
            stored_name="x.pdf",
            file_path="x.pdf",
            file_ext="pdf",
            file_size=10,
            mime_type="application/pdf",
            checksum="x",
            parse_status="success",
            chunk_count=1,
            created_by=1,
            created_at=NOW,
            updated_at=NOW,
        )
    )

    now = utcnow_str()
    admin_session = ChatSession(
        tenant_id=1,
        user_id=1,
        agent_id=admin_agent.id,
        title="管理员对话",
        status=1,
        message_count=2,
        last_message_at=now,
        created_at=now,
        updated_at=now,
    )
    user_session = ChatSession(
        tenant_id=1,
        user_id=2,
        agent_id=user_agent.id,
        title="用户对话",
        status=1,
        message_count=2,
        last_message_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add_all([admin_session, user_session])
    db.flush()

    db.add_all(
        [
            ChatMessage(
                tenant_id=1,
                session_id=admin_session.id,
                role="user",
                content="问题",
                step_index=1,
                status="success",
                token_usage="{}",
                latency_ms=0,
                created_at=now,
            ),
            ChatMessage(
                tenant_id=1,
                session_id=admin_session.id,
                role="assistant",
                agent_id=admin_agent.id,
                content="回答",
                step_index=2,
                status="success",
                token_usage='{"total": 100}',
                latency_ms=800,
                created_at=now,
            ),
            ChatMessage(
                tenant_id=1,
                session_id=user_session.id,
                role="user",
                content="问题",
                step_index=1,
                status="success",
                token_usage="{}",
                latency_ms=0,
                created_at=now,
            ),
            ChatMessage(
                tenant_id=1,
                session_id=user_session.id,
                role="assistant",
                agent_id=user_agent.id,
                content="失败",
                step_index=2,
                status="failed",
                token_usage='{"total": 50}',
                latency_ms=1200,
                created_at=now,
            ),
        ]
    )
    db.commit()
    return admin_agent, user_agent


def test_stats_admin_overview_and_trends(client, admin_headers, ctx):
    db = ctx[1]
    _seed(db)

    overview = client.get("/api/v1/stats/overview", headers=admin_headers).json()["data"]
    assert overview["scope"] == "admin"
    stats = overview["stats"]
    assert stats["agents"] == 2
    assert stats["documents"] == 1
    assert stats["skills"] == 0
    assert stats["today_conversations"] == 2
    assert stats["users"] == 2
    assert stats["models"] == 1
    assert stats["pipelines"] == 0
    assert stats["knowledge_bases"] == 1
    assert stats["messages_today"] == 4
    assert stats["success_rate"] == 50.0
    assert stats["avg_latency"] == 1000

    trends = client.get(
        "/api/v1/stats/trends", headers=admin_headers, params={"days": 7}
    ).json()["data"]
    assert len(trends) == 7
    assert trends[-1]["messages"] == 4
    assert trends[-1]["tokens"] == 150
    assert trends[-1]["date"] == datetime.now(timezone.utc).date().isoformat()
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
    assert any(item["date"] == yesterday and item["messages"] == 0 for item in trends)


def test_stats_user_scope(client, user_headers, ctx):
    db = ctx[1]
    _seed(db)

    overview = client.get("/api/v1/stats/overview", headers=user_headers).json()["data"]
    assert overview["scope"] == "self"
    stats = overview["stats"]
    assert stats["agents"] == 1
    assert stats["documents"] == 0
    assert stats["today_conversations"] == 1
    assert stats["users"] is None
    assert stats["models"] is None
    assert stats["pipelines"] is None
    assert stats["messages_today"] == 2
    assert stats["success_rate"] == 0.0
    assert stats["avg_latency"] == 1200

    trends = client.get(
        "/api/v1/stats/trends", headers=user_headers, params={"days": 3}
    ).json()["data"]
    assert len(trends) == 3
    assert trends[-1]["messages"] == 2
    assert trends[-1]["tokens"] == 50


def test_stats_requires_login(client):
    assert client.get("/api/v1/stats/overview").status_code == 401
    assert client.get("/api/v1/stats/trends").status_code == 401
