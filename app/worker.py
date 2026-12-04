from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from pypdf import PdfReader

from app.chunking import CHUNKER_VERSION, chunk_pages
from app.config import DATABASE_URL, STORAGE_DIR

# Phase 1 has no embeddings yet. This value marks chunks that still need one.
NO_EMBEDDING_YET = "none"


def extract_pages(path):
    reader = PdfReader(str(path))
    # Postgres text columns cannot hold NUL characters, which some PDFs contain.
    return [(page.extract_text() or "").replace("\x00", "") for page in reader.pages]


def _fail(conn, doc_id, message):
    conn.execute(
        "UPDATE documents SET status = 'failed', error = %s WHERE id = %s",
        (message[:500], doc_id),
    )
    conn.commit()


def process_document(doc_id):
    """Extract text, split it into chunks and store them. Safe to run more than once."""
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        doc = conn.execute(
            "SELECT id, owner_id, content_hash, status FROM documents WHERE id = %s", (doc_id,)
        ).fetchone()
        if doc is None:
            return "missing"
        if doc["status"] == "ready":
            return "already ready"

        conn.execute(
            "UPDATE documents SET status = 'processing', error = NULL WHERE id = %s", (doc_id,)
        )
        conn.commit()

        try:
            path = Path(STORAGE_DIR) / str(doc["owner_id"]) / f"{doc['content_hash']}.pdf"
            pages = extract_pages(path)
            chunks = chunk_pages(pages)
            if not chunks:
                _fail(conn, doc_id, "No extractable text (scanned PDF?)")
                return "failed"

            conn.execute(
                "DELETE FROM chunks WHERE document_id = %s AND chunker_version = %s",
                (doc_id, CHUNKER_VERSION),
            )
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO chunks (document_id, owner_id, chunk_index, page_number, text, "
                    "embedding_model, chunker_version) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    [
                        (doc_id, doc["owner_id"], c["chunk_index"], c["page_number"], c["text"],
                         NO_EMBEDDING_YET, CHUNKER_VERSION)
                        for c in chunks
                    ],
                )
            conn.execute(
                "UPDATE documents SET status = 'ready', page_count = %s WHERE id = %s",
                (len(pages), doc_id),
            )
            conn.commit()
            return "ready"
        except Exception as e:
            conn.rollback()
            _fail(conn, doc_id, f"{type(e).__name__}: {e}")
            raise  # let the queue retry
