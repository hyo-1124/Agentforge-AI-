# AgentForge API 接口清单

> 版本：v1.0
> 阶段：阶段三（接口清单）
> 基准路径：`/api/v1`
> 通用规范见《接口规范.md》，字段定义见《数据库设计说明.md》
> 标记：`登录` = 已登录即可；`公开` = 无需鉴权；其余为权限码

## 1. 通用约定

### 1.1 请求头

```http
Authorization: Bearer <access_token>
Content-Type: application/json
Accept: application/json
```

### 1.2 响应体

```json
{ "code": 0, "message": "ok", "data": {} }
```

### 1.3 通用分页参数

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| page | int | 1 | 页码，从 1 开始 |
| page_size | int | 20 | 每页条数，最大 100 |

分页响应：

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "page_size": 20
}
```

### 1.4 时间格式

UTC ISO8601：`2026-11-12T08:30:00Z`。

## 2. 认证 `/auth`

### 2.1 获取图形验证码

`GET /auth/captcha`（公开）

响应：

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "captcha_id": "a1b2c3d4",
    "image_base64": "data:image/png;base64,...",
    "expires_in": 120
  }
}
```

### 2.2 登录

`POST /auth/login`（公开）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| username | string | 是 | 用户名 |
| password | string | 是 | 密码 |
| captcha_id | string | 是 | 验证码 ID |
| captcha_code | string | 是 | 验证码 |

响应：

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "access_token": "eyJhbGciOi...",
    "token_type": "bearer",
    "expires_in": 7200,
    "user": {
      "id": 1,
      "username": "admin",
      "nickname": "超级管理员",
      "email": "admin@agentforge.local",
      "role": "super_admin",
      "permissions": ["user:read", "model:write", "agent:create"]
    }
  }
}
```

错误：`40001` 验证码错误、`40102` 账号密码错误、`40103` 账号锁定、`40300` 账号禁用、`42900` 限流。

### 2.3 退出登录

`POST /auth/logout`（登录）

响应 `data: null`。服务端可选加入 Token 黑名单（MVP 前端清除 Token 即可）。

### 2.4 当前用户

`GET /auth/me`（登录）

响应：

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "id": 1,
    "username": "admin",
    "nickname": "超级管理员",
    "email": "admin@agentforge.local",
    "avatar": null,
    "role": { "code": "super_admin", "name": "超级管理员" },
    "permissions": ["user:read", "role:write", "model:write"]
  }
}
```

### 2.5 发送邮箱验证码

`POST /auth/email-code`（公开，限流）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| email | string | 是 | 邮箱 |
| scene | string | 是 | `register` / `reset` |

响应：`{ "expires_in": 300, "cooldown": 60 }`

错误：`42900` 发送过于频繁、`60005` 邮件发送失败。

### 2.6 邮箱注册

`POST /auth/register`（公开）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| email | string | 是 | 邮箱 |
| email_code | string | 是 | 6 位邮箱验证码 |
| username | string | 是 | 用户名，2~32 位 |
| password | string | 是 | 8~32 位，含字母和数字 |
| nickname | string | 否 | 昵称 |

响应：`{ "user_id": 2 }`

错误：`40002` 邮箱验证码错误、`40900` 用户名/邮箱已存在。

### 2.7 邀请码注册

`POST /auth/register/invite`（公开）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| invite_code | string | 是 | 邀请码 |
| email | string | 是 | 邮箱 |
| email_code | string | 是 | 邮箱验证码 |
| username | string | 是 | 用户名 |
| password | string | 是 | 密码 |
| nickname | string | 否 | 昵称 |

事务：校验邀请码 → 创建用户 → `used_count + 1`。

错误：`40003` 邀请码无效/过期/用尽。

### 2.8 校验邀请码

`GET /invites/{code}/validate`（公开，限流）

响应：

```json
{
  "code": 0,
  "message": "ok",
  "data": { "valid": true, "role": { "id": 3, "name": "普通用户" }, "expires_at": null }
}
```

## 3. 用户与权限

### 3.1 用户列表

`GET /users`（`user:read`）

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| keyword | string | 用户名/邮箱/昵称模糊搜索 |
| role_id | int | 角色过滤 |
| status | int | 1 启用 / 0 禁用 |
| page / page_size | int | 分页 |

响应 `items`：

```json
{
  "id": 1,
  "username": "admin",
  "email": "admin@agentforge.local",
  "nickname": "超级管理员",
  "role": { "id": 1, "code": "super_admin", "name": "超级管理员" },
  "status": 1,
  "last_login_at": "2026-11-12T08:00:00Z",
  "created_at": "2026-11-01T00:00:00Z"
}
```

### 3.2 新增用户

`POST /users`（`user:write`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| username | string | 是 | 2~32 位 |
| email | string | 是 | 邮箱 |
| password | string | 是 | 8~32 位 |
| nickname | string | 否 | 昵称 |
| role_id | int | 是 | 角色 |
| status | int | 否 | 默认 1 |

响应：`{ "id": 3 }`

### 3.3 用户详情

`GET /users/{id}`（`user:read`）

响应字段同列表项，不含密码。

### 3.4 编辑用户

`PUT /users/{id}`（`user:write`）

字段：`nickname/email/role_id/status`（用户名不可改）。

### 3.5 启用/禁用

`PATCH /users/{id}/status`（`user:write`）

请求：`{ "status": 0 }`

规则：不能操作自己；不能禁用最后一个超级管理员。

### 3.6 分配角色

`PUT /users/{id}/role`（`user:write`）

请求：`{ "role_id": 2 }`

### 3.7 重置密码

`POST /users/{id}/reset-password`（`user:write`）

请求：`{ "new_password": "******" }`

### 3.8 角色列表

`GET /roles`（`role:read`）

响应：

```json
[
  { "id": 1, "code": "super_admin", "name": "超级管理员", "is_system": 1, "user_count": 1 },
  { "id": 2, "code": "admin", "name": "管理员", "is_system": 1, "user_count": 0 },
  { "id": 3, "code": "user", "name": "普通用户", "is_system": 1, "user_count": 0 }
]
```

### 3.9 权限点列表

`GET /permissions`（`role:read`）

响应按模块分组：

```json
[
  { "module": "user", "permissions": [{ "id": 1, "code": "user:read", "name": "查看用户" }] }
]
```

### 3.10 角色权限详情

`GET /roles/{id}/permissions`（`role:read`）

响应：`{ "role_id": 2, "permission_ids": [1,2,3] }`

### 3.11 更新角色权限

`PUT /roles/{id}/permissions`（`role:write`）

请求：`{ "permission_ids": [1,2,3] }`

规则：`super_admin` 不可修改。

### 3.12 邀请码列表

`GET /invites`（`invite:read`）

参数：`status`、`keyword`、`page`、`page_size`

响应 `items`：

```json
{
  "id": 1,
  "code": "AB12CD34",
  "role": { "id": 3, "name": "普通用户" },
  "max_uses": 5,
  "used_count": 2,
  "expires_at": "2026-11-19T00:00:00Z",
  "status": 1,
  "created_by": { "id": 1, "username": "admin" },
  "created_at": "2026-11-12T00:00:00Z"
}
```

### 3.13 生成邀请码

`POST /invites`（`invite:write`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| role_id | int | 是 | 注册后角色 |
| max_uses | int | 否 | 默认 1 |
| expires_at | string | 否 | 过期时间，空表示永久 |
| remark | string | 否 | 备注 |

响应：`{ "id": 1, "code": "AB12CD34", "register_url": "/register/invite?invite_code=AB12CD34" }`

### 3.14 作废邀请码

`PATCH /invites/{id}/status`（`invite:write`）

请求：`{ "status": 0 }`

## 4. 模型配置 `/models`

### 4.1 模型列表

`GET /models`（`model:read`）

参数：`keyword`、`provider`、`model_type`、`status`、`page`、`page_size`

响应 `items`：`id/name/provider/model_type/model_name/base_url/api_key_hint/temperature/max_tokens/top_p/is_default/status/created_at/updated_at`（不含明文 Key）。

### 4.2 新增模型

`POST /models`（`model:write`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| name | string | 是 | 唯一 |
| provider | string | 是 | openai/azure/ollama/custom |
| model_type | string | 是 | general/custom |
| model_name | string | 是 | 模型标识 |
| base_url | string | 否 | API 地址 |
| api_key | string | 条件 | 自定义模型一般必填 |
| temperature | float | 否 | 默认 0.7 |
| max_tokens | int | 否 | 默认 2048 |
| top_p | float | 否 | 默认 1.0 |
| config | object | 否 | 扩展参数 |
| is_default | int | 否 | 默认 0 |
| status | int | 否 | 默认 1 |

### 4.3 模型详情

`GET /models/{id}`（`model:read`）

### 4.4 编辑模型

`PUT /models/{id}`（`model:write`）

`api_key` 留空表示不修改；传新值则覆盖并重新加密。

### 4.5 删除模型

`DELETE /models/{id}`（`model:write`）

规则：引用该模型的 Agent 的 `model_id` 置空，需提示。

### 4.6 连通性测试（已保存）

`POST /models/{id}/test`（`model:test`）

响应：

```json
{
  "success": true,
  "latency_ms": 820,
  "reply_preview": "你好，我是...",
  "model": "gpt-4o"
}
```

失败：`60001` + 可读原因。

### 4.7 连通性测试（未保存）

`POST /models/test`（`model:test`）

请求为模型配置字段（`provider/model_name/base_url/api_key/config`）。

### 4.8 设为默认

`PATCH /models/{id}/default`（`model:write`）

规则：清空其他模型默认标记。

### 4.9 可用模型列表（下拉用）

`GET /models/available`（`model:use`）

仅返回启用模型的精简字段，供 Agent 表单选择：

```json
[
  { "id": 1, "name": "GPT-4o", "provider": "openai", "model_name": "gpt-4o" }
]
```

## 5. AI 助手 `/agents`

### 5.1 Agent 列表

`GET /agents`（`agent:read`）

参数：`keyword`、`agent_type`、`status`、`page`、`page_size`

响应 `items`：

```json
{
  "id": 1,
  "name": "知识检索助手",
  "agent_type": "retrieval",
  "description": "基于知识库回答问题",
  "model": { "id": 1, "name": "GPT-4o" },
  "knowledge_base_count": 2,
  "skill_count": 1,
  "created_by": 1,
  "status": 1,
  "created_at": "2026-11-12T00:00:00Z",
  "updated_at": "2026-11-12T00:00:00Z"
}
```

### 5.2 新增 Agent

`POST /agents`（`agent:create`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| name | string | 是 | 名称 |
| avatar | string | 否 | 头像 |
| agent_type | string | 是 | general/retrieval/approval |
| description | string | 否 | 描述 |
| system_prompt | string | 是 | 1~5000 字 |
| model_id | int | 是 | 启用模型 |
| temperature | float | 否 | 覆盖值 |
| max_tokens | int | 否 | 覆盖值 |
| knowledge_base_ids | int[] | 否 | 绑定知识库 |
| skill_ids | int[] | 否 | 绑定 Skill |

响应：`{ "id": 2 }`

### 5.3 Agent 详情

`GET /agents/{id}`（`agent:read`）

响应含 `system_prompt/model/knowledge_bases/skills`。

### 5.4 编辑 Agent

`PUT /agents/{id}`（本人创建或 `agent:write`）

字段同新增。

### 5.5 删除 Agent

`DELETE /agents/{id}`（本人创建或 `agent:write`）

规则：被协同流程引用时返回 `40900`，需先移除节点。

### 5.6 绑定知识库

`PUT /agents/{id}/knowledge-bases`（本人创建或 `agent:write`）

请求：`{ "knowledge_base_ids": [1,2] }`

### 5.7 绑定 Skill

`PUT /agents/{id}/skills`（本人创建、`agent:write` 或 `skill:bind`）

请求：

```json
{
  "items": [
    { "skill_id": 1, "sort_order": 1, "enabled": 1 }
  ]
}
```

### 5.8 测试 Agent

`POST /agents/{id}/test`（`agent:read`）

请求：`{ "content": "帮我查一下报销标准" }`

响应：SSE（事件同对话：`start/step/delta/done/error`），不创建会话记录。

## 6. Agent 协同 `/pipelines`

### 6.1 流程列表

`GET /pipelines`（`pipeline:read`）

参数：`keyword`、`status`、`page`、`page_size`

响应 `items`：`id/name/description/mode/node_count/status/created_at/updated_at`。

### 6.2 新增流程

`POST /pipelines`（`pipeline:write`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| name | string | 是 | 名称 |
| description | string | 否 | 描述 |
| mode | string | 否 | MVP 固定 `serial` |
| node_config | array | 是 | 1~10 个节点 |
| status | int | 否 | 默认 1 |

`node_config`：

```json
[
  { "order": 1, "agent_id": 1, "name": "知识检索" },
  { "order": 2, "agent_id": 2, "name": "结果审批" }
]
```

### 6.3 流程详情

`GET /pipelines/{id}`（`pipeline:read`）

### 6.4 编辑流程

`PUT /pipelines/{id}`（`pipeline:write`）

### 6.5 删除流程

`DELETE /pipelines/{id}`（`pipeline:write`）

### 6.6 校验流程

`POST /pipelines/{id}/validate`（`pipeline:write`）

响应：

```json
{
  "valid": false,
  "errors": [
    { "order": 2, "agent_id": 9, "message": "Agent 已禁用" }
  ]
}
```

## 7. 知识库 `/knowledge-bases`

### 7.1 知识库列表

`GET /knowledge-bases`（`knowledge:read`）

参数：`keyword`、`status`、`page`、`page_size`

响应 `items`：`id/name/description/embedding_model/chunk_size/chunk_overlap/doc_count/status/created_at/updated_at`。

### 7.2 新增知识库

`POST /knowledge-bases`（`knowledge:write`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| name | string | 是 | 名称 |
| description | string | 否 | 描述 |
| embedding_model | string | 否 | 默认 text-embedding-3-small |
| chunk_size | int | 否 | 100~2000，默认 500 |
| chunk_overlap | int | 否 | 0~500 且小于 chunk_size，默认 50 |
| status | int | 否 | 默认 1 |

### 7.3 知识库详情

`GET /knowledge-bases/{id}`（`knowledge:read`）

### 7.4 编辑知识库

`PUT /knowledge-bases/{id}`（`knowledge:write`）

### 7.5 删除知识库

`DELETE /knowledge-bases/{id}`（`knowledge:write`）

规则：级联删除文档记录、本地文件、Chroma collection。

### 7.6 文档列表

`GET /knowledge-bases/{id}/files`（`knowledge:read`）

参数：`parse_status`、`keyword`、`page`、`page_size`

响应 `items`：`id/original_name/file_ext/file_size/chunk_count/parse_status/error_msg/created_at`。

### 7.7 上传文档

`POST /knowledge-bases/{id}/files`（`knowledge:upload`，multipart）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| file | file | 是 | PDF/DOC/DOCX/TXT，≤20MB |

响应：

```json
{
  "id": 10,
  "original_name": "制度.pdf",
  "parse_status": "pending",
  "chunk_count": 0
}
```

错误：`41300` 超限、`41500` 类型不支持、`60002` 解析失败。

### 7.8 删除文档

`DELETE /knowledge-bases/{id}/files/{file_id}`（`knowledge:write`）

### 7.9 重新解析

`POST /knowledge-bases/{id}/files/{file_id}/reparse`（`knowledge:write`）

响应：`{ "parse_status": "pending" }`

### 7.10 召回测试

`GET /knowledge-bases/{id}/search`（`knowledge:read`）

参数：`query`（必填）、`top_k`（默认 5，1~10）

响应：

```json
{
  "items": [
    {
      "content": "差旅报销标准为...",
      "score": 0.87,
      "source": { "file_id": 10, "file_name": "制度.pdf", "chunk_index": 3 }
    }
  ]
}
```

## 8. Skill `/skills`

### 8.1 Skill 列表

`GET /skills`（`skill:read`）

参数：`keyword`、`type`、`status`、`page`、`page_size`

响应 `items`：`id/name/description/type/version/status/agent_count/usage_30d/created_at/updated_at`。

### 8.2 新增 Skill

`POST /skills`（`skill:write`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| name | string | 是 | 唯一 |
| description | string | 否 | 描述 |
| type | string | 是 | MVP 仅 `prompt` |
| content | string | 是 | 1~5000 字 |
| schema | object | 否 | 参数定义 |
| config | object | 否 | 扩展配置 |
| status | int | 否 | 默认 1 |

### 8.3 Skill 详情

`GET /skills/{id}`（`skill:read`）

### 8.4 编辑 Skill

`PUT /skills/{id}`（`skill:write`）

规则：内容变更时 `version + 1`；非 `prompt` 类型返回 `40000`。

### 8.5 删除 Skill

`DELETE /skills/{id}`（`skill:write`）

### 8.6 调用统计

`GET /skills/{id}/usage`（`stats:read`）

参数：`start_date`、`end_date`、`group_by`（`day` / `agent`）

响应：

```json
{
  "total": 128,
  "success": 120,
  "failed": 8,
  "trend": [{ "date": "2026-11-12", "count": 12 }],
  "by_agent": [{ "agent_id": 2, "agent_name": "结果审批", "count": 80 }],
  "recent": [
    { "created_at": "2026-11-12T08:00:00Z", "agent_name": "结果审批", "status": "success", "latency_ms": 900 }
  ]
}
```

## 9. 对话 `/chat`

### 9.1 会话列表

`GET /chat/sessions`（`chat:read`）

参数：`page`、`page_size`

响应 `items`：`id/title/pipeline/agent/message_count/last_message_at/created_at`。

### 9.2 新建会话

`POST /chat/sessions`（`chat:run`）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| pipeline_id | int | 二选一 | 协同流程 |
| agent_id | int | 二选一 | 单 Agent |
| title | string | 否 | 默认「新对话」 |

### 9.3 会话详情

`GET /chat/sessions/{id}`（`chat:read`）

### 9.4 重命名会话

`PATCH /chat/sessions/{id}`（`chat:read`）

请求：`{ "title": "报销标准咨询" }`

### 9.5 删除会话

`DELETE /chat/sessions/{id}`（`chat:read`）

### 9.6 消息列表

`GET /chat/sessions/{id}/messages`（`chat:read`）

参数：`page`、`page_size`（按时间倒序分页）

响应 `items`：

```json
{
  "id": 101,
  "role": "assistant",
  "agent": { "id": 2, "name": "结果审批" },
  "content": "审核通过...",
  "step_index": 2,
  "status": "success",
  "token_usage": { "prompt": 320, "completion": 180, "total": 500 },
  "latency_ms": 4200,
  "created_at": "2026-11-12T08:00:00Z"
}
```

### 9.7 发送消息（SSE）

`POST /chat/sessions/{id}/messages`（`chat:run`）

请求：

```http
Accept: text/event-stream
Content-Type: application/json

{ "content": "帮我查一下报销标准" }
```

事件：

```text
event: start
data: {"message_id": 101, "trace_id": "..."}

event: step
data: {"step_index": 1, "agent_id": 1, "agent_name": "知识检索"}

event: delta
data: {"step_index": 1, "agent_id": 1, "content": "根据制度..."}

event: done
data: {"message_id": 101, "token_usage": {"prompt": 320, "completion": 180, "total": 500}, "latency_ms": 4200}

event: error
data: {"code": 60004, "message": "协同流程在步骤 2 中断"}
```

### 9.8 停止生成

`POST /chat/sessions/{id}/stop`（`chat:run`）

请求：`{ "message_id": 101 }`

响应：`{ "stopped": true }`

## 10. 统计与系统

### 10.1 工作台统计

`GET /stats/overview`（登录）

数据范围：管理员统计全量；普通用户统计本人创建的 Agent、上传文档与对话。

响应：

```json
{
  "agent_count": 2,
  "knowledge_doc_count": 12,
  "skill_count": 3,
  "today_chat_count": 8
}
```

### 10.2 操作日志

`GET /operation-logs`（`user:read`）

参数：`start_date`、`end_date`、`module`、`user_id`、`page`、`page_size`

响应 `items`：`id/created_at/user/module/action/target_type/target_id/ip`。

### 10.3 健康检查

`GET /api/v1/health`（公开）

响应：`{ "status": "ok", "version": "0.1.0" }`

## 11. 权限码与接口映射

| 权限码 | 接口 |
| --- | --- |
| `user:read` | `GET /users`、`GET /users/{id}`、`GET /operation-logs` |
| `user:write` | `POST/PUT/PATCH /users*`、`POST /users/{id}/reset-password` |
| `role:read` | `GET /roles`、`GET /permissions`、`GET /roles/{id}/permissions` |
| `role:write` | `PUT /roles/{id}/permissions` |
| `invite:read` | `GET /invites` |
| `invite:write` | `POST /invites`、`PATCH /invites/{id}/status` |
| `model:read` | `GET /models*` |
| `model:write` | `POST/PUT/DELETE /models*`、`PATCH /models/{id}/default` |
| `model:test` | `POST /models/{id}/test`、`POST /models/test` |
| `model:use` | `GET /models/available`、创建/编辑 Agent 时选择模型 |
| `agent:read` | `GET /agents*`、`POST /agents/{id}/test` |
| `agent:create` | `POST /agents`；本人创建的 Agent 可编辑/删除/绑定 |
| `agent:write` | 管理任意 `PUT/DELETE /agents*`、`PUT /agents/{id}/knowledge-bases` |
| `skill:bind` | 将 Skill 绑定到任意 Agent（`PUT /agents/{id}/skills`） |
| `pipeline:read` | `GET /pipelines*` |
| `pipeline:write` | `POST/PUT/DELETE /pipelines*`、`POST /pipelines/{id}/validate` |
| `pipeline:run` | 发起协同对话 |
| `knowledge:read` | `GET /knowledge-bases*`、`GET .../search` |
| `knowledge:write` | `POST/PUT/DELETE /knowledge-bases*`、删除/重解析文档 |
| `knowledge:upload` | `POST /knowledge-bases/{id}/files` |
| `skill:read` | `GET /skills*` |
| `skill:write` | `POST/PUT/DELETE /skills*` |
| `chat:read` | `GET /chat/sessions*`、`PATCH/DELETE /chat/sessions/{id}` |
| `chat:run` | `POST /chat/sessions`、`POST /chat/sessions/{id}/messages`、`/stop` |
| `stats:read` | `GET /stats/overview`、`GET /skills/{id}/usage` |
| `system:config` | 系统配置（MVP 暂不开放接口） |

## 12. 错误码速查

| code | 含义 |
| --- | --- |
| 40000 | 参数校验失败 |
| 40001 | 图形验证码错误/过期 |
| 40002 | 邮箱验证码错误/过期 |
| 40003 | 邀请码无效/过期/用尽 |
| 40100 | 未登录 |
| 40101 | Token 过期 |
| 40102 | 账号或密码错误 |
| 40103 | 账号锁定 |
| 40300 | 无权限/账号禁用 |
| 40400 | 资源不存在 |
| 40900 | 资源冲突 |
| 41300 | 文件超限 |
| 41500 | 文件类型不支持 |
| 42900 | 请求过于频繁 |
| 50000 | 服务内部错误 |
| 60001 | 模型调用失败 |
| 60002 | 文档解析失败 |
| 60003 | 向量入库/召回失败 |
| 60004 | 协同流程中断 |
| 60005 | 邮件发送失败 |
