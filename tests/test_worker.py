import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import DATABASE_URL
from app.main import app
from app.worker import process_document

client = TestClient(app)
PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr("app.documents.STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr("app.documents.enqueue_document", lambda doc_id: None)


def make_user():
    email = f"user-{uuid.uuid4().hex[:10]}@testmail.dev"
    body = {"email": email, "password": PASSWORD}
    assert client.post("/auth/register", json=body).status_code == 201
    token = client.post("/auth/login", json=body).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload_pdf(headers):
    content = b"%PDF-1.4\n%" + uuid.uuid4().hex.encode()
    r = client.post(
        "/documents", headers=headers, files={"file": ("r.pdf", content, "application/pdf")}
    )
    assert r.status_code == 201
    return r.json()["id"]


def db_rows(sql, params):
    with psycopg.connect(DATABASE_URL) as conn:
        return conn.execute(sql, params).fetchall()


def fake_pages(monkeypatch, pages):
    monkeypatch.setattr("app.worker.extract_pages", lambda path: pages)


def test_process_document_creates_chunks_and_marks_ready(monkeypatch):
    doc_id = upload_pdf(make_user())
    fake_pages(monkeypatch, ["Total revenue grew this year.", "", "Borrowings fell sharply."])

    assert process_document(doc_id) == "ready"

    rows = db_rows("SELECT page_number FROM chunks WHERE document_id = %s ORDER BY chunk_index", (doc_id,))
    assert [r[0] for r in rows] == [1, 3]
    assert db_rows("SELECT status, page_count FROM documents WHERE id = %s", (doc_id,))[0] == ("ready", 3)


def test_processing_twice_does_not_duplicate_chunks(monkeypatch):
    doc_id = upload_pdf(make_user())
    fake_pages(monkeypatch, ["One page of text."])

    assert process_document(doc_id) == "ready"
    assert process_document(doc_id) == "already ready"
    assert db_rows("SELECT count(*) FROM chunks WHERE document_id = %s", (doc_id,))[0][0] == 1


def test_pdf_without_text_is_marked_failed(monkeypatch):
    doc_id = upload_pdf(make_user())
    fake_pages(monkeypatch, ["", "   "])

    assert process_document(doc_id) == "failed"
    status, error = db_rows("SELECT status, error FROM documents WHERE id = %s", (doc_id,))[0]
    assert status == "failed"
    assert "No extractable text" in error


def test_search_returns_only_the_callers_chunks(monkeypatch):
    a, b = make_user(), make_user()
    doc_id = upload_pdf(a)
    fake_pages(monkeypatch, ["Revenue grew.", "Borrowings fell sharply this year."])
    process_document(doc_id)

    r = client.get("/search", params={"q": "borrowings"}, headers=a)
    assert r.status_code == 200
    results = r.json()["results"]
    assert len(results) == 1
    assert results[0]["page_number"] == 2

    assert client.get("/search", params={"q": "borrowings"}, headers=b).json()["results"] == []


def test_search_requires_login():
    assert client.get("/search", params={"q": "borrowings"}).status_code == 401
