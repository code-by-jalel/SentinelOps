"""Connection helper for demo-db that keeps the db_active_connections gauge honest."""
import os
from contextlib import contextmanager

import psycopg2

from common.metrics import DB_ACTIVE_CONNECTIONS


def _params() -> dict:
    return dict(
        host=os.getenv("DB_HOST", "demo-db"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "demo"),
        user=os.getenv("DB_USER", "demo"),
        password=os.getenv("DB_PASSWORD", "demo"),
        connect_timeout=int(os.getenv("DB_CONNECT_TIMEOUT", "2")),
    )


def open_connection(service: str):
    """Open a raw connection (caller must call close_connection)."""
    conn = psycopg2.connect(**_params())
    DB_ACTIVE_CONNECTIONS.labels(service=service).inc()
    return conn


def close_connection(service: str, conn) -> None:
    try:
        conn.close()
    finally:
        DB_ACTIVE_CONNECTIONS.labels(service=service).dec()


@contextmanager
def connection(service: str):
    conn = open_connection(service)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        close_connection(service, conn)
