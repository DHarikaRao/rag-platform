import os

import psycopg
import redis
from fastapi import FastAPI

app = FastAPI(title="RAG Platform")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://rag:rag@localhost:5432/rag")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")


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
