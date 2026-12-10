from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password, verify_password
from app.db.bootstrap import ensure_seed_data
from app.models.auth import Base, Permission, Role, RolePermission, User


def _session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, future=True)()


def test_bootstrap_is_idempotent():
    engine, db = _session()
    try:
        first = ensure_seed_data(db)
        second = ensure_seed_data(db)

        assert db.query(Role).count() == 3
        assert db.query(Permission).count() == 26
        assert db.query(RolePermission).count() == 61
        assert db.query(User).filter(User.username == "admin").count() == 1
        assert first["roles"] == second["roles"] == 3
        assert first["permissions"] == second["permissions"] == 26
        assert first["role_permissions"] == second["role_permissions"] == 61

        admin = db.query(User).filter(User.username == "admin").first()
        assert admin.must_change_password == 1
        assert verify_password("admin123", admin.password_hash)
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_bootstrap_does_not_reset_existing_admin_password_or_flag():
    engine, db = _session()
    try:
        ensure_seed_data(db)
        admin = db.query(User).filter(User.username == "admin").first()
        admin.password_hash = hash_password("changed123")
        admin.must_change_password = 0
        db.commit()

        ensure_seed_data(db)

        db.expire_all()
        admin = db.query(User).filter(User.username == "admin").first()
        assert admin.must_change_password == 0
        assert verify_password("changed123", admin.password_hash)
        assert not verify_password("admin123", admin.password_hash)
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
