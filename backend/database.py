import psycopg2
from psycopg2.pool import SimpleConnectionPool
from contextlib import contextmanager
import logging

logger = logging.getLogger("saathi.db")

DB_PARAMS = {
    "dbname": "saathi_db",
    "user": "medusa_user",
    "password": "Saanvi02052016@",
    "host": "127.0.0.1",
    "port": 5432
}

pool = SimpleConnectionPool(minconn=1, maxconn=20, **DB_PARAMS)

ADDRESS_DB_PARAMS = {
    "dbname": "address_db",
    "user": "medusa_user",
    "password": "Saanvi02052016@",
    "host": "127.0.0.1",
    "port": 5432
}

address_pool = SimpleConnectionPool(minconn=1, maxconn=10, **ADDRESS_DB_PARAMS)

@contextmanager
def get_db_cursor(commit=False):
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            yield cur
        if commit:
            conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error(f"Database error encountered: {exc}", exc_info=True)
        raise exc
    finally:
        pool.putconn(conn)

@contextmanager
def get_address_db_cursor():
    conn = address_pool.getconn()
    try:
        with conn.cursor() as cur:
            yield cur
    except Exception as exc:
        logger.error(f"Address DB error encountered: {exc}", exc_info=True)
        raise exc
    finally:
        address_pool.putconn(conn)
