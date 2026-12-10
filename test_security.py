import pytest

from app.core.security import hash_password, verify_password


def test_hash_and_verify_password() -> None:
    password_hash = hash_password("admin123")
    assert password_hash != "admin123"
    assert verify_password("admin123", password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_reject_password_over_72_bytes() -> None:
    with pytest.raises(ValueError):
        hash_password("a" * 73)
    assert not verify_password("a" * 73, hash_password("admin123"))


def test_verify_invalid_hash_returns_false() -> None:
    assert not verify_password("admin123", "not-a-bcrypt-hash")
