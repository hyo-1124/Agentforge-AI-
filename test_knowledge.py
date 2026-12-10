from pathlib import Path
from types import SimpleNamespace

from app.models.knowledge import KnowledgeFile
from app.services import knowledge_service, vector_store


class FakeVectorStore:
    def __init__(self):
        self.upserted = []
        self.deleted = []
        self.dropped = []

    def upsert_chunks(self, kb_id, file_id, file_name, chunks):
        self.upserted.append((kb_id, file_id, file_name, list(chunks)))

    def delete_file_chunks(self, kb_id, file_id):
        self.deleted.append((kb_id, file_id))

    def drop_collection(self, kb_id):
        self.dropped.append(kb_id)

    def query_chunks(self, kb_id, query, top_k):
        if not self.upserted:
            return []
        _, file_id, file_name, _ = self.upserted[-1]
        return [
            {
                "id": f"{file_id}:0",
                "content": "差旅住宿标准为每晚 500 元。",
                "distance": 0.2,
                "metadata": {"file_id": file_id, "file_name": file_name, "chunk_index": 0},
            }
        ]


def _patch_storage(monkeypatch, tmp_path, max_mb=20):
    fake = FakeVectorStore()
    settings = SimpleNamespace(UPLOAD_DIR=str(tmp_path), MAX_UPLOAD_MB=max_mb)
    monkeypatch.setattr(knowledge_service, "get_settings", lambda: settings)
    monkeypatch.setattr(vector_store, "upsert_chunks", fake.upsert_chunks)
    monkeypatch.setattr(vector_store, "delete_file_chunks", fake.delete_file_chunks)
    monkeypatch.setattr(vector_store, "drop_collection", fake.drop_collection)
    monkeypatch.setattr(vector_store, "query_chunks", fake.query_chunks)
    return fake


def _create_kb(client, headers, **overrides):
    payload = {
        "name": "制度库",
        "description": "企业制度",
        "embedding_model": "text-embedding-3-small",
        "chunk_size": 100,
        "chunk_overlap": 0,
        "status": 1,
    }
    payload.update(overrides)
    return client.post("/api/v1/knowledge-bases", headers=headers, json=payload)


def _upload(client, headers, kb_id, name, content, mime="text/plain"):
    return client.post(
        f"/api/v1/knowledge-bases/{kb_id}/files",
        headers=headers,
        files={"file": (name, content, mime)},
    )


def test_knowledge_lifecycle(client, admin_headers, ctx, monkeypatch, tmp_path):
    db = ctx[1]
    fake = _patch_storage(monkeypatch, tmp_path)

    created = _create_kb(client, admin_headers)
    assert created.status_code == 200
    kb_id = created.json()["data"]["id"]

    detail = client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=admin_headers).json()["data"]
    assert detail["name"] == "制度库"
    assert detail["chunk_size"] == 100
    assert detail["doc_count"] == 0
    assert detail["chunk_total"] == 0
    assert detail["created_by_name"] == "admin"

    available = client.get("/api/v1/knowledge-bases/available", headers=admin_headers).json()["data"]
    assert available == [{"id": kb_id, "name": "制度库", "doc_count": 0}]

    updated = client.put(
        f"/api/v1/knowledge-bases/{kb_id}",
        headers=admin_headers,
        json={"name": "制度库2", "description": "更新", "chunk_size": 120},
    )
    assert updated.status_code == 200
    detail = client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=admin_headers).json()["data"]
    assert detail["name"] == "制度库2"
    assert detail["chunk_size"] == 120
    assert detail["chunk_overlap"] == 0

    content = "差旅报销制度。".encode("utf-8") * 40
    uploaded = _upload(client, admin_headers, kb_id, "notes.txt", content)
    assert uploaded.status_code == 200
    file_data = uploaded.json()["data"]
    assert file_data["parse_status"] == "success"
    assert file_data["chunk_count"] == 3
    assert fake.upserted and len(fake.upserted[-1][3]) == 3

    detail = client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=admin_headers).json()["data"]
    assert detail["doc_count"] == 1
    assert detail["chunk_total"] == 3
    assert detail["parse_failed_count"] == 0

    listed = client.get(
        f"/api/v1/knowledge-bases/{kb_id}/files",
        headers=admin_headers,
        params={"keyword": "not", "parse_status": "success"},
    ).json()["data"]
    assert listed["total"] == 1
    assert listed["items"][0]["original_name"] == "notes.txt"
    file_id = listed["items"][0]["id"]

    reparsed = client.post(
        f"/api/v1/knowledge-bases/{kb_id}/files/{file_id}/reparse",
        headers=admin_headers,
    )
    assert reparsed.status_code == 200
    assert reparsed.json()["data"]["parse_status"] == "success"

    search = client.get(
        f"/api/v1/knowledge-bases/{kb_id}/search",
        headers=admin_headers,
        params={"query": "住宿标准", "top_k": 3},
    )
    assert search.status_code == 200
    search_data = search.json()["data"]
    assert len(search_data["items"]) == 1
    item = search_data["items"][0]
    assert item["score"] == 0.8
    assert item["document_name"] == "notes.txt"
    assert item["source"]["file_id"] == file_id

    deleted_doc = client.delete(
        f"/api/v1/knowledge-bases/{kb_id}/files/{file_id}",
        headers=admin_headers,
    )
    assert deleted_doc.status_code == 200
    assert client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=admin_headers).json()["data"]["doc_count"] == 0

    _upload(client, admin_headers, kb_id, "again.txt", content)
    folder = Path(tmp_path) / f"kb_{kb_id}"
    assert folder.exists()
    deleted = client.delete(f"/api/v1/knowledge-bases/{kb_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=admin_headers).status_code == 404
    assert not folder.exists()
    assert kb_id in fake.dropped
    db.expire_all()
    assert db.query(KnowledgeFile).count() == 0


def test_knowledge_validation_and_permissions(client, admin_headers, user_headers, ctx, monkeypatch, tmp_path):
    _patch_storage(monkeypatch, tmp_path)
    assert _create_kb(client, admin_headers).status_code == 200
    assert _create_kb(client, admin_headers).status_code == 409
    assert _create_kb(client, admin_headers, name="  ").status_code == 400
    assert _create_kb(client, admin_headers, name="X" * 51).status_code == 400
    assert _create_kb(client, admin_headers, name="低切片", chunk_size=50).status_code == 400
    assert _create_kb(client, admin_headers, name="高重叠", chunk_size=100, chunk_overlap=100).status_code == 400
    assert _create_kb(client, admin_headers, name="坏状态", status=3).status_code == 400

    assert _create_kb(client, user_headers, name="普通用户库").status_code == 403
    kb_id = client.get("/api/v1/knowledge-bases", headers=admin_headers).json()["data"]["items"][0]["id"]
    assert _upload(client, user_headers, kb_id, "a.txt", b"hello").status_code == 200
    assert client.put(
        f"/api/v1/knowledge-bases/{kb_id}", headers=user_headers, json={"name": "越权"}
    ).status_code == 403

    assert client.get("/api/v1/knowledge-bases/9999", headers=admin_headers).status_code == 404
    assert _upload(client, admin_headers, 9999, "a.txt", b"hello").status_code == 404
    assert client.get(
        "/api/v1/knowledge-bases/9999/files", headers=admin_headers
    ).status_code == 404


def test_upload_rejections_and_parse_failure(client, admin_headers, monkeypatch, tmp_path):
    fake = _patch_storage(monkeypatch, tmp_path, max_mb=1)
    kb_id = _create_kb(client, admin_headers).json()["data"]["id"]

    unsupported = _upload(client, admin_headers, kb_id, "virus.exe", b"abc")
    assert unsupported.status_code == 415
    assert unsupported.json()["code"] == 41500

    empty = _upload(client, admin_headers, kb_id, "empty.txt", b"")
    assert empty.status_code == 400

    oversized = _upload(client, admin_headers, kb_id, "big.txt", b"a" * (1024 * 1024 + 1))
    assert oversized.status_code == 413
    assert oversized.json()["code"] == 41300

    doc = _upload(client, admin_headers, kb_id, "old.doc", b"legacy", mime="application/msword")
    assert doc.status_code == 200
    doc_data = doc.json()["data"]
    assert doc_data["parse_status"] == "failed"
    assert "暂不支持" in doc_data["error_msg"]
    assert fake.upserted == []

    detail = client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=admin_headers).json()["data"]
    assert detail["doc_count"] == 1
    assert detail["parse_failed_count"] == 1
    assert detail["chunk_total"] == 0

    search = client.get(
        f"/api/v1/knowledge-bases/{kb_id}/search",
        headers=admin_headers,
        params={"query": "制度"},
    )
    assert search.status_code == 200
    assert search.json()["data"]["items"] == []
    assert search.json()["data"]["message"] == "该知识库暂无解析成功的文档"
