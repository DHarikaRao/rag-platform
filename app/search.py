from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.db import get_conn

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
def search(
    q: str = Query(min_length=2, max_length=200),
    limit: int = Query(5, ge=1, le=20),
    user=Depends(get_current_user),
    conn=Depends(get_conn),
):
    """Keyword search over the caller's own chunks only."""
    rows = conn.execute(
        """
        SELECT c.document_id, d.filename, c.page_number, c.chunk_index, c.text,
               ts_rank(c.tsv, websearch_to_tsquery('english', %s)) AS score
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE c.owner_id = %s AND c.tsv @@ websearch_to_tsquery('english', %s)
        ORDER BY score DESC
        LIMIT %s
        """,
        (q, str(user["id"]), q, limit),
    ).fetchall()
    return {
        "query": q,
        "results": [
            {
                "document_id": str(r["document_id"]),
                "filename": r["filename"],
                "page_number": r["page_number"],
                "score": float(r["score"]),
                "text": r["text"][:400],
            }
            for r in rows
        ],
    }
