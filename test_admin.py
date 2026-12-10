def test_list_users(client, admin_headers):
    resp = client.get("/api/v1/users", headers=admin_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["total"] >= 2
    usernames = {item["username"] for item in data["items"]}
    assert {"admin", "bob"} <= usernames
    admin = next(item for item in data["items"] if item["username"] == "admin")
    assert admin["role_code"] == "super_admin"


def test_list_users_requires_permission(client, user_headers):
    resp = client.get("/api/v1/users", headers=user_headers)
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301


def test_user_lifecycle(client, admin_headers):
    created = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": "carol",
            "email": "carol@test.local",
            "password": "carol1234",
            "nickname": "Carol",
            "role": "user",
        },
    )
    assert created.status_code == 200
    user_id = created.json()["data"]["id"]

    detail = client.get(f"/api/v1/users/{user_id}", headers=admin_headers)
    assert detail.json()["data"]["username"] == "carol"

    updated = client.put(
        f"/api/v1/users/{user_id}",
        headers=admin_headers,
        json={"nickname": "Carol New", "email": "carol2@test.local"},
    )
    assert updated.status_code == 200
    assert client.get(f"/api/v1/users/{user_id}", headers=admin_headers).json()["data"]["nickname"] == "Carol New"

    disabled = client.patch(f"/api/v1/users/{user_id}/status", headers=admin_headers, json={"status": 0})
    assert disabled.status_code == 200
    assert disabled.json()["data"]["status"] == 0

    bad = client.post(
        f"/api/v1/users/{user_id}/reset-password",
        headers=admin_headers,
        json={"new_password": "short"},
    )
    assert bad.status_code == 400

    reset = client.post(
        f"/api/v1/users/{user_id}/reset-password",
        headers=admin_headers,
        json={"new_password": "newpass123"},
    )
    assert reset.status_code == 200


def test_cannot_disable_self(client, admin_headers, ctx):
    from app.models.auth import User

    db = ctx[1]
    admin_id = db.query(User).filter(User.username == "admin").first().id
    resp = client.patch(f"/api/v1/users/{admin_id}/status", headers=admin_headers, json={"status": 0})
    assert resp.status_code == 400
    assert resp.json()["code"] == 40000


def test_roles_and_permissions(client, admin_headers, ctx):
    roles = client.get("/api/v1/roles", headers=admin_headers)
    assert roles.status_code == 200
    assert len(roles.json()["data"]) == 3
    assert any(role["user_count"] >= 1 for role in roles.json()["data"])

    groups = client.get("/api/v1/permissions", headers=admin_headers)
    assert groups.status_code == 200
    modules = {group["module"] for group in groups.json()["data"]}
    assert {"user", "model", "chat"} <= modules

    db = ctx[1]
    from app.models.auth import Role

    admin_role = db.query(Role).filter(Role.code == "admin").first()

    updated = client.put(
        f"/api/v1/roles/{admin_role.id}/permissions",
        headers=admin_headers,
        json={"permission_codes": ["user:read", "chat:read"]},
    )
    assert updated.status_code == 200
    assert set(updated.json()["data"]["permission_codes"]) == {"user:read", "chat:read"}

    super_role = db.query(Role).filter(Role.code == "super_admin").first()
    forbidden = client.put(
        f"/api/v1/roles/{super_role.id}/permissions",
        headers=admin_headers,
        json={"permission_codes": []},
    )
    assert forbidden.status_code == 400


def test_invite_lifecycle(client, admin_headers):
    created = client.post(
        "/api/v1/invites",
        headers=admin_headers,
        json={"role": "user", "max_uses": 2, "expires_at": "2026-12-31T00:00:00+08:00", "remark": "test"},
    )
    assert created.status_code == 200
    data = created.json()["data"]
    code = data["code"]
    assert data["register_url"].endswith(code)

    listing = client.get("/api/v1/invites", headers=admin_headers)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] >= 1

    valid = client.get(f"/api/v1/invites/{code}/validate")
    assert valid.status_code == 200
    assert valid.json()["data"]["valid"] is True

    disabled = client.patch(f"/api/v1/invites/{data['id']}/status", headers=admin_headers, json={"status": 0})
    assert disabled.status_code == 200

    invalid = client.get(f"/api/v1/invites/{code}/validate")
    assert invalid.status_code == 400
    assert invalid.json()["code"] == 40003


def test_operation_logs(client, admin_headers):
    client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"username": "dave", "email": "dave@test.local", "password": "dave1234", "role": "user"},
    )
    resp = client.get("/api/v1/operation-logs", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["total"] >= 1
    first = data["items"][0]
    assert first["module"] == "user"
    assert first["action"] == "user.create"
    assert isinstance(first["detail"], dict)
    assert first["username"] == "admin"
