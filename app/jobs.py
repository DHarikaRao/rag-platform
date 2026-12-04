from redis import Redis
from rq import Queue, Retry

from app.config import REDIS_URL


def get_queue():
    return Queue("ingest", connection=Redis.from_url(REDIS_URL))


def enqueue_document(doc_id: str):
    """Put a document on the ingest queue. The worker runs app.worker.process_document."""
    get_queue().enqueue(
        "app.worker.process_document",
        doc_id,
        job_timeout=900,
        retry=Retry(max=3, interval=[10, 60, 300]),
    )
