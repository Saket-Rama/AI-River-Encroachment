"""MySQL connection and transaction helpers for RiverWatch AI."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Generator

import pymysql
from flask import current_app
from pymysql.cursors import DictCursor


def get_connection(config: dict[str, Any] | None = None) -> pymysql.connections.Connection:
    """Open a new PyMySQL connection using Flask app config or provided mapping."""
    cfg = config or current_app.config
    return pymysql.connect(
        host=cfg["MYSQL_HOST"],
        port=int(cfg["MYSQL_PORT"]),
        user=cfg["MYSQL_USER"],
        password=cfg["MYSQL_PASSWORD"],
        database=cfg["MYSQL_DB"],
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
    )


@contextmanager
def db_cursor(
    commit: bool = False, config: dict[str, Any] | None = None
) -> Generator[DictCursor, None, None]:
    """Context manager yielding a MySQL DictCursor with automatic commit/rollback."""
    conn = get_connection(config=config)
    try:
        with conn.cursor() as cursor:
            yield cursor
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_database_health(config: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Check whether MySQL is reachable and core schema tables exist."""
    try:
        with db_cursor(commit=False, config=config) as cursor:
            cursor.execute("SELECT 1 AS ok")
            cursor.execute("SHOW TABLES")
            tables = {str(next(iter(row.values()))).lower() for row in cursor.fetchall()}
        required = {"users", "analysis_records", "activity_logs"}
        missing = sorted(required - tables)
        if missing:
            return False, f"Missing required MySQL tables: {', '.join(missing)}"
        return True, "MySQL connected and schema verified"
    except Exception as exc:
        return False, f"MySQL unavailable: {exc}"
