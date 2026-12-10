# Personal WeChat bridge for AgentForge

This service logs into personal WeChat (Web/UOS via wechat4u puppet) and forwards messages to AgentForge:

- AgentForge inbound: `POST /api/v1/channels/weixin/inbound`
- Auth: `X-Channel-Token: $CHANNEL_BRIDGE_TOKEN`
- Platform control/status: `GET /status` on port `8787`
- Platform reconnect: `POST /control/restart` on port `8787`

## Platform flow

All QR scanning, login status, reconnect and account binding are completed in the AgentForge "微信接入" page. The page shows the current QR code and polls the bridge status; no local QR file or command is required.

## Run

1. Set `CHANNEL_BRIDGE_TOKEN` in `.env` (same value as AgentForge backend).
2. Start AgentForge with the bridge overlay:
   `docker compose -f docker-compose.yml -f docker-compose.wechat.yml up -d --build`
3. Open AgentForge → "微信接入" → scan the QR code shown on the page.
4. Send `/bind <code>` from the personal WeChat account that should be bound to the platform account.

## Notes

- Personal Web WeChat may be unavailable for some accounts.
- The bridge exposes its control endpoint only on the internal Docker network.
- Group replies are disabled by default. Enable with `WECHAT_REPLY_GROUPS=true`.
- This bridge is independent and does not use OpenClaw.
