import psycopg
from psycopg.rows import dict_row

from app.config import DATABASE_URL


def get_conn():
    """One connection per request. Endpoints call conn.commit() when they write."""
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        yield conn
