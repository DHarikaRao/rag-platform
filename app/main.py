import psycopg
import redis
from fastapi import FastAPI

from app.auth import router as auth_router
from app.config import DATABASE_URL, REDIS_URL
from app.documents import router as documents_router
from app.search import router as search_router

app = FastAPI(title="RAG Platform")
app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(search_router)


@app.get("/health")
def health():
    status = {"api": "ok"}
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        status["postgres"] = "ok"
    except Exception as e:
        status["postgres"] = f"error: {type(e).__name__}"
    try:
        redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2).ping()
        status["redis"] = "ok"
    except Exception as e:
        status["redis"] = f"error: {type(e).__name__}"
    return status
