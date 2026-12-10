import base64
import os

from app.core.wecom_crypto import WeComCrypto
from app.models.agent import Agent
from app.models.channel import ChannelConversation, ChannelMessage
from app.models.model_config import ModelConfig
from app.services import channel_service, chat_service

NOW = "2026-01-01 00:00:00"


def _seed_model(db) -> ModelConfig:
    model = ModelConfig(
        tenant_id=1,
        name="微信对话模型",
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


def _seed_agent(db, model_id: int, name: str = "微信助手") -> Agent:
    agent = Agent(
        tenant_id=1,
        name=name,
        agent_type="general",
        description="",
        system_prompt="你是微信助手",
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
        self.calls = []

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
        if usage_out is not None:
            usage_out.update({"prompt": 10, "completion": 5, "total": 15})
        yield "微信回复"


def _bind_code(client, headers, channel="weixin"):
    response = client.post(
        f"/api/v1/channels/{channel}/bind-code",
        headers=headers,
        json={"channel": channel},
    )
    assert response.status_code == 200
    return response.json()["data"]["code"]


def _inbound(client, content, message_id, user_id="wxid_test", token=None):
    headers = {"X-Channel-Token": token} if token else {}
    return client.post(
        "/api/v1/channels/weixin/inbound",
        headers=headers,
        json={
            "channel": "weixin",
            "account_id": "default",
            "external_user_id": user_id,
            "external_message_id": message_id,
            "external_conversation_id": f"dm_{user_id}",
            "message_type": "text",
            "content": content,
        },
    )


def test_bind_and_inbound_chat(client, admin_headers, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    _seed_agent(db, model.id)
    fake = FakeStream()
    monkeypatch.setattr(chat_service, "stream_chat", fake)

    code = _bind_code(client, admin_headers)
    bound = _inbound(client, f"/bind {code}", "msg-bind-1")
    assert bound.status_code == 200
    assert "绑定成功" in bound.json()["data"]["reply"]

    sent = _inbound(client, "你好", "msg-chat-1")
    assert sent.status_code == 200
    data = sent.json()["data"]
    assert data["reply"] == "微信回复"
    assert data["session_id"]
    assert data["duplicate"] is False

    conv = (
        db.query(ChannelConversation)
        .filter(ChannelConversation.external_user_id == "wxid_test")
        .first()
    )
    assert conv is not None
    assert conv.session_id == data["session_id"]

    duplicate = _inbound(client, "你好", "msg-chat-1")
    assert duplicate.status_code == 200
    assert duplicate.json()["data"]["duplicate"] is True
    assert duplicate.json()["data"]["reply"] == "微信回复"
    assert len(fake.calls) == 1

    message = (
        db.query(ChannelMessage)
        .filter(ChannelMessage.external_message_id == "msg-chat-1")
        .first()
    )
    assert message.status == "success"
    assert message.response_text == "微信回复"


def test_unbound_user_gets_bind_prompt(client):
    response = _inbound(client, "你好", "msg-unbound-1", user_id="wxid_unbound")
    assert response.status_code == 200
    assert "尚未绑定" in response.json()["data"]["reply"]


def test_bridge_token_required_when_configured(client, ctx, monkeypatch):
    monkeypatch.setattr(channel_service.settings, "CHANNEL_BRIDGE_TOKEN", "secret-token")
    unauthorized = _inbound(client, "你好", "msg-token-1", user_id="wxid_token")
    assert unauthorized.status_code == 401
    authorized = _inbound(
        client, "你好", "msg-token-2", user_id="wxid_token", token="secret-token"
    )
    assert authorized.status_code == 200


def test_weixin_bridge_status_and_restart_proxy(client, admin_headers, monkeypatch):
    monkeypatch.setattr(
        channel_service,
        "get_weixin_bridge_status",
        lambda: {
            "available": True,
            "state": "waiting",
            "qr": {"data_url": "data:image/png;base64,abc"},
        },
    )
    monkeypatch.setattr(
        channel_service,
        "restart_weixin_bridge",
        lambda: {"available": True, "state": "restarting"},
    )

    status = client.get("/api/v1/channels/weixin/bridge", headers=admin_headers)
    assert status.status_code == 200
    assert status.json()["data"]["state"] == "waiting"
    assert status.json()["data"]["qr"]["data_url"].startswith("data:image/png")

    restart = client.post("/api/v1/channels/weixin/bridge/restart", headers=admin_headers)
    assert restart.status_code == 200
    assert restart.json()["data"]["state"] == "restarting"


def test_wecom_callback_verification(client, monkeypatch):
    token = "wecom-token"
    key = base64.b64encode(os.urandom(32)).decode("ascii").rstrip("=")
    monkeypatch.setattr(channel_service.settings, "WECOM_CORP_ID", "corp123")
    monkeypatch.setattr(channel_service.settings, "WECOM_TOKEN", token)
    monkeypatch.setattr(channel_service.settings, "WECOM_ENCODING_AES_KEY", key)

    crypto = WeComCrypto(token, key, "corp123")
    echostr = crypto.encrypt("hello-wecom")
    timestamp = "1700000000"
    nonce = "nonce"
    signature = crypto.signature(timestamp, nonce, echostr)

    response = client.get(
        "/api/v1/channels/wecom/callback",
        params={
            "msg_signature": signature,
            "timestamp": timestamp,
            "nonce": nonce,
            "echostr": echostr,
        },
    )
    assert response.status_code == 200
    assert response.text == "hello-wecom"


def test_openai_compatible_provider(client, ctx, monkeypatch):
    db = ctx[1]
    model = _seed_model(db)
    agent = _seed_agent(db, model.id, "微信助手")
    monkeypatch.setattr(
        channel_service,
        "call_chat",
        lambda *args, **kwargs: {
            "content": "来自 AgentForge 的回复",
            "latency_ms": 10,
            "token_usage": {"prompt": 3, "completion": 4, "total": 7},
        },
    )

    models = client.get("/api/v1/channels/openai/v1/models")
    assert models.status_code == 200
    ids = [item["id"] for item in models.json()["data"]]
    assert f"agentforge/{agent.id}" in ids

    response = client.post(
        "/api/v1/channels/openai/v1/chat/completions",
        json={
            "model": f"agentforge/{agent.id}",
            "messages": [{"role": "user", "content": "你好"}],
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["message"]["content"] == "来自 AgentForge 的回复"
    assert data["usage"]["total_tokens"] == 7
