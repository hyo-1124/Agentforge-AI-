-- AgentForge MVP 初始化数据（可重复执行）
-- 执行方式：sqlite3 data/agentforge.db < deploy/sql/seed.sql
-- 注意：默认 admin 账号仅用于开发/演示，生产部署必须修改密码或删除该账号

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- 角色
-- ---------------------------------------------------------------------------
INSERT OR IGNORE INTO roles (code, name, description, is_system) VALUES
    ('super_admin', '超级管理员', '系统最高权限，可管理角色与系统配置', 1),
    ('admin',       '管理员',     '管理用户、模型、Agent、知识库与 Skill', 1),
    ('user',        '普通用户',   '使用 Agent、知识库与协同流程', 1);

-- ---------------------------------------------------------------------------
-- 权限点
-- ---------------------------------------------------------------------------
INSERT OR IGNORE INTO permissions (code, name, module, description) VALUES
    ('user:read',       '查看用户',     'user',      '查看用户列表与详情'),
    ('user:write',      '管理用户',     'user',      '新增、编辑、启用/禁用用户'),
    ('role:read',       '查看角色',     'user',      '查看角色与权限配置'),
    ('role:write',      '管理角色',     'user',      '编辑角色与权限分配'),
    ('invite:read',     '查看邀请码',   'user',      '查看邀请码列表'),
    ('invite:write',    '管理邀请码',   'user',      '生成、作废邀请码'),
    ('model:read',      '查看模型',     'model',     '查看模型配置列表'),
    ('model:write',     '管理模型',     'model',     '新增、编辑、删除模型配置'),
    ('model:test',      '测试模型',     'model',     '执行模型连通性测试'),
    ('model:use',       '使用模型',     'model',     '在 Agent 中使用已配置模型'),
    ('agent:read',      '查看 Agent',   'agent',     '查看 AI 助手列表与详情'),
    ('agent:write',     '管理 Agent',   'agent',     '编辑、删除任意 Agent'),
    ('agent:create',    '创建 Agent',   'agent',     '创建自己的 AI 助手'),
    ('pipeline:read',   '查看协同流程', 'pipeline',  '查看 Agent 协同编排'),
    ('pipeline:write',  '管理协同流程', 'pipeline',  '创建、编辑、删除协同流程'),
    ('pipeline:run',    '执行协同流程', 'pipeline',  '发起多 Agent 协同对话'),
    ('knowledge:read',  '查看知识库',   'knowledge', '查看知识库与文档'),
    ('knowledge:write', '管理知识库',   'knowledge', '创建、编辑、删除知识库'),
    ('knowledge:upload','上传文档',     'knowledge', '上传并解析知识库文档'),
    ('skill:read',      '查看 Skill',   'skill',     '查看 Skill 列表与统计'),
    ('skill:write',     '管理 Skill',   'skill',     '新增、编辑、删除 Skill'),
    ('skill:bind',      '绑定 Skill',   'skill',     '将 Skill 绑定到 Agent'),
    ('chat:read',       '查看对话',     'chat',      '查看历史会话与消息'),
    ('chat:run',        '发起对话',     'chat',      '发起 Agent / 协同对话'),
    ('stats:read',      '查看统计',     'stats',     '查看调用频率与用量统计'),
    ('system:config',   '系统配置',     'system',    '修改系统级配置');

-- ---------------------------------------------------------------------------
-- 角色-权限映射
-- ---------------------------------------------------------------------------
-- 超级管理员：全部权限
INSERT OR IGNORE INTO role_permission (role_id, permission_id)
SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
WHERE r.code = 'super_admin';

-- 管理员：除系统配置外的全部权限
INSERT OR IGNORE INTO role_permission (role_id, permission_id)
SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
WHERE r.code = 'admin' AND p.code <> 'system:config';

-- 普通用户：使用类权限
INSERT OR IGNORE INTO role_permission (role_id, permission_id)
SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
WHERE r.code = 'user' AND p.code IN (
    'model:use',
    'agent:read', 'agent:create',
    'pipeline:read', 'pipeline:run',
    'knowledge:read', 'knowledge:upload',
    'skill:read',
    'chat:read', 'chat:run'
);

-- ---------------------------------------------------------------------------
-- 默认管理员（admin / admin123，仅开发环境）
-- bcrypt cost=12
-- ---------------------------------------------------------------------------
INSERT OR IGNORE INTO users (username, email, password_hash, nickname, role_id, status, must_change_password)
SELECT 'admin', 'admin@agentforge.local',
       '$2b$12$6Fnyj0FfmfqkU/B3j7ri..iLPqarXXLwZ.U8qemnTLNofNcWnTBTi',
       '超级管理员', r.id, 1, 1
FROM roles r WHERE r.code = 'super_admin';
