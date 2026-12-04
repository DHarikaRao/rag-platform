import hashlib
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse

from app.auth import get_current_user
from app.config import MAX_UPLOAD_BYTES, STORAGE_DIR
from app.db import get_conn
from app.jobs import enqueue_document

router = APIRouter(prefix="/documents", tags=["documents"])


def doc_json(row):
    return {
        "id": str(row["id"]),
        "filename": row["filename"],
        "status": row["status"],
        "created_at": row["created_at"].isoformat(),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile = File(...),
    user=Depends(get_current_user),
    conn=Depends(get_conn),
):
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File too large")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF files are accepted")

    content_hash = hashlib.sha256(data).hexdigest()
    owner_id = str(user["id"])

    # The file is stored under its hash, so the same bytes always map to the same path.
    path = Path(STORAGE_DIR) / owner_id / f"{content_hash}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

    row = conn.execute(
        """
        INSERT INTO documents (owner_id, filename, content_hash)
        VALUES (%s, %s, %s)
        ON CONFLICT (owner_id, content_hash) DO NOTHING
        RETURNING id, filename, status, created_at
        """,
        (owner_id, file.filename or "unnamed.pdf", content_hash),
    ).fetchone()

    if row is None:
        # This user already uploaded identical bytes: return the existing document (idempotent).
        existing = conn.execute(
            "SELECT id, filename, status, created_at FROM documents "
            "WHERE owner_id = %s AND content_hash = %s",
            (owner_id, content_hash),
        ).fetchone()
        return JSONResponse(status_code=200, content={**doc_json(existing), "duplicate": True})

    conn.commit()
    enqueue_document(str(row["id"]))
    return {**doc_json(row), "duplicate": False}


@router.get("")
def list_documents(user=Depends(get_current_user), conn=Depends(get_conn)):
    rows = conn.execute(
        "SELECT id, filename, status, created_at FROM documents "
        "WHERE owner_id = %s ORDER BY created_at DESC",
        (str(user["id"]),),
    ).fetchall()
    return [doc_json(r) for r in rows]


@router.get("/{doc_id}")
def get_document(doc_id: UUID, user=Depends(get_current_user), conn=Depends(get_conn)):
    row = conn.execute(
        "SELECT id, filename, status, created_at FROM documents WHERE id = %s AND owner_id = %s",
        (str(doc_id), str(user["id"])),
    ).fetchone()
    if row is None:
        # 404, not 403: do not reveal that someone else's document exists.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc_json(row)
