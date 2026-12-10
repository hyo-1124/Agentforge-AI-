-- AgentForge MVP 数据库结构（SQLite 3.35+）
-- 执行方式：sqlite3 data/agentforge.db < deploy/sql/schema.sql
-- 约定：
--   1. 主键统一 INTEGER PRIMARY KEY AUTOINCREMENT
--   2. 时间统一 TEXT，UTC，ISO8601（YYYY-MM-DD HH:MM:SS）
--   3. 业务表统一 tenant_id 预留多租户（DX-05），MVP 固定为 1
--   4. JSON 字段统一 TEXT，应用层序列化，关键字段加 json_valid 校验
--   5. 外键需在连接上执行 PRAGMA foreign_keys = ON

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- ---------------------------------------------------------------------------
-- 1. 角色
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS roles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL DEFAULT 1,
    code        TEXT    NOT NULL,
    name        TEXT    NOT NULL,
    description TEXT,
    is_system   INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (tenant_id, code)
);

-- ---------------------------------------------------------------------------
-- 2. 权限点（全局定义，不区分租户）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS permissions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL,
    module      TEXT    NOT NULL,
    description TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------------
-- 3. 角色-权限关联
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS role_permission (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    role_id       INTEGER NOT NULL,
    permission_id INTEGER NOT NULL,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (role_id)       REFERENCES roles(id)       ON DELETE CASCADE,
    FOREIGN KEY (permission_id) REFERENCES permissions(id) ON DELETE CASCADE,
    UNIQUE (role_id, permission_id)
);

-- ---------------------------------------------------------------------------
-- 4. 用户
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id          INTEGER NOT NULL DEFAULT 1,
    username           TEXT    NOT NULL,
    email              TEXT    NOT NULL,
    password_hash      TEXT    NOT NULL,
    nickname           TEXT,
    avatar             TEXT,
    role_id            INTEGER NOT NULL,
    status             INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    must_change_password INTEGER NOT NULL DEFAULT 0,
    failed_login_count INTEGER NOT NULL DEFAULT 0,
    locked_until       TEXT,
    last_login_at      TEXT,
    created_at         TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at         TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (role_id) REFERENCES roles(id),
    UNIQUE (tenant_id, username),
    UNIQUE (tenant_id, email)
);

-- ---------------------------------------------------------------------------
-- 5. 邀请码
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS invite_code (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL DEFAULT 1,
    code        TEXT    NOT NULL UNIQUE,
    role_id     INTEGER NOT NULL,
    created_by  INTEGER NOT NULL,
    max_uses    INTEGER NOT NULL DEFAULT 1,
    used_count  INTEGER NOT NULL DEFAULT 0,
    expires_at  TEXT,
    status      INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    remark      TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (role_id)    REFERENCES roles(id),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

-- ---------------------------------------------------------------------------
-- 6. 模型配置
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS models (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id         INTEGER NOT NULL DEFAULT 1,
    name              TEXT    NOT NULL,
    provider          TEXT    NOT NULL DEFAULT 'openai',
    model_type        TEXT    NOT NULL DEFAULT 'general' CHECK (model_type IN ('general', 'custom')),
    model_name        TEXT    NOT NULL,
    base_url          TEXT,
    api_key_encrypted TEXT,
    api_key_hint      TEXT,
    temperature       REAL    NOT NULL DEFAULT 0.7,
    max_tokens        INTEGER NOT NULL DEFAULT 2048,
    top_p             REAL    NOT NULL DEFAULT 1.0,
    config            TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(config)),
    is_default        INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    status            INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_by        INTEGER,
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (created_by) REFERENCES users(id),
    UNIQUE (tenant_id, name)
);

-- ---------------------------------------------------------------------------
-- 7. AI 助手（Agent）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id     INTEGER NOT NULL DEFAULT 1,
    name          TEXT    NOT NULL,
    avatar        TEXT,
    agent_type    TEXT    NOT NULL DEFAULT 'general' CHECK (agent_type IN ('general', 'retrieval', 'approval')),
    description   TEXT,
    system_prompt TEXT    NOT NULL DEFAULT '',
    model_id      INTEGER,
    temperature   REAL,
    max_tokens    INTEGER,
    config        TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(config)),
    status        INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_by    INTEGER,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (model_id)  REFERENCES models(id) ON DELETE SET NULL,
    FOREIGN KEY (created_by) REFERENCES users(id)
);

-- ---------------------------------------------------------------------------
-- 8. Agent 协同编排
--    node_config 为串行节点数组（DX-01 预留分支/并行/循环）：
--    [{"order":1,"agent_id":1,"name":"检索"},{"order":2,"agent_id":2,"name":"审批"}]
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_pipeline (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL DEFAULT 1,
    name        TEXT    NOT NULL,
    description TEXT,
    mode        TEXT    NOT NULL DEFAULT 'serial' CHECK (mode IN ('serial', 'branch', 'parallel')),
    node_config TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(node_config)),
    status      INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_by  INTEGER,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

-- ---------------------------------------------------------------------------
-- 9. 知识库
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS knowledge_base (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL DEFAULT 1,
    name            TEXT    NOT NULL,
    description     TEXT,
    embedding_model TEXT    NOT NULL DEFAULT 'text-embedding-3-small',
    chunk_size      INTEGER NOT NULL DEFAULT 500,
    chunk_overlap   INTEGER NOT NULL DEFAULT 50,
    doc_count       INTEGER NOT NULL DEFAULT 0,
    status          INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_by      INTEGER,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

-- ---------------------------------------------------------------------------
-- 10. 知识库文件
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS knowledge_file (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id         INTEGER NOT NULL DEFAULT 1,
    knowledge_base_id INTEGER NOT NULL,
    original_name     TEXT    NOT NULL,
    stored_name       TEXT    NOT NULL,
    file_path         TEXT    NOT NULL,
    file_ext          TEXT    NOT NULL,
    file_size         INTEGER NOT NULL DEFAULT 0,
    mime_type         TEXT,
    checksum          TEXT,
    parse_status      TEXT    NOT NULL DEFAULT 'pending'
                      CHECK (parse_status IN ('pending', 'parsing', 'success', 'failed')),
    chunk_count       INTEGER NOT NULL DEFAULT 0,
    error_msg         TEXT,
    created_by        INTEGER,
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (knowledge_base_id) REFERENCES knowledge_base(id) ON DELETE CASCADE,
    FOREIGN KEY (created_by)        REFERENCES users(id)
);

-- ---------------------------------------------------------------------------
-- 11. Skill
--    type/schema 为 DX-02 预留：prompt（MVP）/ http / code / mcp
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS skill (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL DEFAULT 1,
    name        TEXT    NOT NULL,
    description TEXT,
    type        TEXT    NOT NULL DEFAULT 'prompt' CHECK (type IN ('prompt', 'http', 'code', 'mcp')),
    content     TEXT    NOT NULL DEFAULT '',
    schema      TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(schema)),
    config      TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(config)),
    version     INTEGER NOT NULL DEFAULT 1,
    is_public   INTEGER NOT NULL DEFAULT 0 CHECK (is_public IN (0, 1)),
    status      INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_by  INTEGER,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (created_by) REFERENCES users(id),
    UNIQUE (tenant_id, name)
);

-- ---------------------------------------------------------------------------
-- 12. Skill-Agent 绑定
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS skill_agent_bind (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id  INTEGER NOT NULL DEFAULT 1,
    skill_id   INTEGER NOT NULL,
    agent_id   INTEGER NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    enabled    INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    created_at TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (skill_id) REFERENCES skill(id) ON DELETE CASCADE,
    FOREIGN KEY (agent_id) REFERENCES agent(id) ON DELETE CASCADE,
    UNIQUE (skill_id, agent_id)
);

-- ---------------------------------------------------------------------------
-- 13. Agent-知识库 绑定（MVP 支持一个 Agent 绑定多个知识库）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_knowledge_bind (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id         INTEGER NOT NULL DEFAULT 1,
    agent_id          INTEGER NOT NULL,
    knowledge_base_id INTEGER NOT NULL,
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (agent_id)          REFERENCES agent(id)          ON DELETE CASCADE,
    FOREIGN KEY (knowledge_base_id) REFERENCES knowledge_base(id) ON DELETE CASCADE,
    UNIQUE (agent_id, knowledge_base_id)
);

-- ---------------------------------------------------------------------------
-- 14. 对话会话
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chat_session (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL DEFAULT 1,
    user_id         INTEGER NOT NULL,
    pipeline_id     INTEGER,
    agent_id        INTEGER,
    title           TEXT    NOT NULL DEFAULT '新对话',
    status          INTEGER NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    message_count   INTEGER NOT NULL DEFAULT 0,
    last_message_at TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id)     REFERENCES users(id),
    FOREIGN KEY (pipeline_id) REFERENCES agent_pipeline(id) ON DELETE SET NULL,
    FOREIGN KEY (agent_id)    REFERENCES agent(id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------------
-- 15. 对话消息
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chat_message (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL DEFAULT 1,
    session_id  INTEGER NOT NULL,
    role        TEXT    NOT NULL CHECK (role IN ('system', 'user', 'assistant', 'tool')),
    agent_id    INTEGER,
    content     TEXT    NOT NULL DEFAULT '',
    step_index  INTEGER NOT NULL DEFAULT 0,
    status      TEXT    NOT NULL DEFAULT 'success'
                CHECK (status IN ('streaming', 'success', 'failed')),
    trace_id    TEXT,
    token_usage TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(token_usage)),
    citations   TEXT,
    latency_ms  INTEGER,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (session_id) REFERENCES chat_session(id) ON DELETE CASCADE,
    FOREIGN KEY (agent_id)   REFERENCES agent(id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------------
-- 16. Skill 调用日志（统计调用频率）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS skill_usage_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL DEFAULT 1,
    skill_id    INTEGER NOT NULL,
    agent_id    INTEGER,
    session_id  INTEGER,
    message_id  INTEGER,
    trace_id    TEXT,
    input_text  TEXT,
    output_text TEXT,
    status      TEXT    NOT NULL DEFAULT 'success'
                CHECK (status IN ('success', 'failed')),
    latency_ms  INTEGER,
    token_usage TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(token_usage)),
    error_msg   TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (skill_id)   REFERENCES skill(id) ON DELETE CASCADE,
    FOREIGN KEY (agent_id)   REFERENCES agent(id) ON DELETE SET NULL,
    FOREIGN KEY (session_id) REFERENCES chat_session(id) ON DELETE SET NULL,
    FOREIGN KEY (message_id) REFERENCES chat_message(id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------------
-- 17. 操作日志（P0 EX-03，管理员关键操作留痕）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS operation_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id   INTEGER NOT NULL DEFAULT 1,
    user_id     INTEGER,
    module      TEXT    NOT NULL,
    action      TEXT    NOT NULL,
    target_type TEXT,
    target_id   INTEGER,
    detail      TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
    ip          TEXT,
    user_agent  TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------------
-- 索引
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_users_tenant_role      ON users (tenant_id, role_id);
CREATE INDEX IF NOT EXISTS idx_users_status           ON users (status);
CREATE INDEX IF NOT EXISTS idx_invite_code_status     ON invite_code (status, expires_at);
CREATE INDEX IF NOT EXISTS idx_invite_code_creator    ON invite_code (created_by);
CREATE INDEX IF NOT EXISTS idx_models_status          ON models (status);
CREATE INDEX IF NOT EXISTS idx_agent_model            ON agent (model_id);
CREATE INDEX IF NOT EXISTS idx_agent_status           ON agent (status);
CREATE INDEX IF NOT EXISTS idx_pipeline_status        ON agent_pipeline (status);
CREATE INDEX IF NOT EXISTS idx_knowledge_base_status  ON knowledge_base (status);
CREATE INDEX IF NOT EXISTS idx_knowledge_file_kb      ON knowledge_file (knowledge_base_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_file_status  ON knowledge_file (parse_status);
CREATE INDEX IF NOT EXISTS idx_skill_status           ON skill (status);
CREATE INDEX IF NOT EXISTS idx_skill_type             ON skill (type);
CREATE INDEX IF NOT EXISTS idx_skill_agent_agent      ON skill_agent_bind (agent_id);
CREATE INDEX IF NOT EXISTS idx_agent_kb_agent         ON agent_knowledge_bind (agent_id);
CREATE INDEX IF NOT EXISTS idx_chat_session_user      ON chat_session (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chat_session_pipeline  ON chat_session (pipeline_id);
CREATE INDEX IF NOT EXISTS idx_chat_message_session   ON chat_message (session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chat_message_trace     ON chat_message (trace_id);
CREATE INDEX IF NOT EXISTS idx_skill_usage_skill      ON skill_usage_log (skill_id, created_at);
CREATE INDEX IF NOT EXISTS idx_skill_usage_agent      ON skill_usage_log (agent_id, created_at);
CREATE INDEX IF NOT EXISTS idx_skill_usage_created    ON skill_usage_log (created_at);
CREATE INDEX IF NOT EXISTS idx_operation_log_user     ON operation_log (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_operation_log_module   ON operation_log (module, created_at);
