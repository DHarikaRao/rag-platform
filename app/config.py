import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://rag:rag@localhost:5432/rag")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Dev default only. In real use, set JWT_SECRET in the environment (never commit it).
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-change-me-not-a-real-secret-key-00000")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))

STORAGE_DIR = os.getenv("STORAGE_DIR", "storage")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
