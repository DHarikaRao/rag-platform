from redis import Redis
from rq import Queue, Worker

from app.config import REDIS_URL

if __name__ == "__main__":
    connection = Redis.from_url(REDIS_URL)
    Worker([Queue("ingest", connection=connection)], connection=connection).work()
