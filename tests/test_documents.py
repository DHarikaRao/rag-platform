import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
PASSWORD = "correct-horse-battery"
PDF = b"%PDF-1.4\n%a tiny test file\n"


@pytest.fixture(autouse=True)
def storage_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("app.documents.STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr("app.documents.enqueue_document", lambda doc_id: None)


def make_user():
    email = f"user-{uuid.uuid4().hex[:10]}@testmail.dev"
    body = {"email": email, "password": PASSWORD}
    assert client.post("/auth/register", json=body).status_code == 201
    token = client.post("/auth/login", json=body).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload(headers, content=PDF, name="report.pdf", content_type="application/pdf"):
    return client.post(
        "/documents", headers=headers, files={"file": (name, content, content_type)}
    )


def test_upload_creates_pending_document_and_lists_it():
    headers = make_user()
    r = upload(headers)
    assert r.status_code == 201
    doc = r.json()
    assert doc["status"] == "pending"
    assert doc["filename"] == "report.pdf"
    assert doc["duplicate"] is False

    listed = client.get("/documents", headers=headers).json()
    assert [d["id"] for d in listed] == [doc["id"]]


def test_same_file_twice_returns_same_document():
    headers = make_user()
    first = upload(headers).json()
    r = upload(headers)
    assert r.status_code == 200
    assert r.json()["id"] == first["id"]
    assert r.json()["duplicate"] is True
    assert len(client.get("/documents", headers=headers).json()) == 1


def test_two_users_can_upload_the_same_file():
    a, b = make_user(), make_user()
    id_a = upload(a).json()["id"]
    id_b = upload(b).json()["id"]
    assert id_a != id_b


def test_user_cannot_see_another_users_documents():
    a, b = make_user(), make_user()
    doc_id = upload(a).json()["id"]
    assert client.get("/documents", headers=b).json() == []
    assert client.get(f"/documents/{doc_id}", headers=b).status_code == 404
    assert client.get(f"/documents/{doc_id}", headers=a).status_code == 200


def test_non_pdf_is_rejected():
    headers = make_user()
    r = upload(headers, content=b"just some text", name="notes.txt", content_type="text/plain")
    assert r.status_code == 415


def test_upload_requires_login():
    r = client.post("/documents", files={"file": ("a.pdf", PDF, "application/pdf")})
    assert r.status_code == 401
