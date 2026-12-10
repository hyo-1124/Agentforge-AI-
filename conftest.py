import os

os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.jwt import create_access_token
from app.core.security import hash_password
from app.db.session import get_db
from app.main import app
from app.models.auth import Base, Permission, Role, RolePermission, User

PERMISSIONS = [
    ("user:read", "查看用户", "user"),
    ("user:write", "管理用户", "user"),
    ("role:read", "查看角色", "user"),
    ("role:write", "管理角色", "user"),
    ("invite:read", "查看邀请码", "user"),
    ("invite:write", "管理邀请码", "user"),
    ("model:read", "查看模型", "model"),
    ("model:write", "管理模型", "model"),
    ("model:test", "测试模型", "model"),
    ("model:use", "使用模型", "model"),
    ("agent:read", "查看 Agent", "agent"),
    ("agent:create", "创建 Agent", "agent"),
    ("agent:write", "管理 Agent", "agent"),
    ("pipeline:read", "查看协同流程", "pipeline"),
    ("pipeline:write", "管理协同流程", "pipeline"),
    ("pipeline:run", "执行协同流程", "pipeline"),
    ("knowledge:read", "查看知识库", "knowledge"),
    ("knowledge:write", "管理知识库", "knowledge"),
    ("knowledge:upload", "上传知识库文档", "knowledge"),
    ("skill:read", "查看 Skill", "skill"),
    ("skill:write", "管理 Skill", "skill"),
    ("skill:bind", "绑定 Skill", "skill"),
    ("stats:read", "查看统计", "stats"),
    ("chat:read", "查看对话", "chat"),
    ("chat:run", "发起对话", "chat"),
    ("system:config", "系统配置", "system"),
]


def _seed(db) -> None:
    roles = {}
    for code, name in (("super_admin", "超级管理员"), ("admin", "管理员"), ("user", "普通用户")):
        role = Role(tenant_id=1, code=code, name=name, is_system=1)
        db.add(role)
        roles[code] = role

    perms = {}
    for code, name, module in PERMISSIONS:
        perm = Permission(code=code, name=name, module=module)
        db.add(perm)
        perms[code] = perm
    db.flush()

    for perm in perms.values():
        db.add(RolePermission(role_id=roles["super_admin"].id, permission_id=perm.id))
    for code in (
        "model:use",
        "agent:read",
        "agent:create",
        "pipeline:read",
        "pipeline:run",
        "knowledge:read",
        "knowledge:upload",
        "skill:read",
        "chat:read",
        "chat:run",
    ):
        db.add(RolePermission(role_id=roles["user"].id, permission_id=perms[code].id))

    db.add(
        User(
            tenant_id=1,
            username="admin",
            email="admin@test.local",
            password_hash=hash_password("admin123"),
            nickname="超级管理员",
            role_id=roles["super_admin"].id,
            status=1,
            created_at="2026-01-01 00:00:00",
            updated_at="2026-01-01 00:00:00",
        )
    )
    db.add(
        User(
            tenant_id=1,
            username="bob",
            email="bob@test.local",
            password_hash=hash_password("bob12345"),
            nickname="普通用户",
            role_id=roles["user"].id,
            status=1,
            created_at="2026-01-01 00:00:00",
            updated_at="2026-01-01 00:00:00",
        )
    )
    db.commit()


@pytest.fixture()
def ctx():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    db = session_factory()
    _seed(db)

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, db
    app.dependency_overrides.clear()
    db.close()
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def client(ctx):
    return ctx[0]


@pytest.fixture()
def admin_headers(ctx):
    db = ctx[1]
    admin = db.query(User).filter(User.username == "admin").first()
    return {"Authorization": f"Bearer {create_access_token(admin.id)}"}


@pytest.fixture()
def user_headers(ctx):
    db = ctx[1]
    user = db.query(User).filter(User.username == "bob").first()
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}
