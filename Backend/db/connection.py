"""
Backend/db/connection.py
MySQL connection pool and schema introspection for the bought-leaf database.
"""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import mysql.connector
from mysql.connector.pooling import MySQLConnectionPool
from dotenv import load_dotenv
import structlog

load_dotenv()
log = structlog.get_logger()


# ── Connection pool ───────────────────────────────────────────────────────────

def _build_pool() -> MySQLConnectionPool:
    return MySQLConnectionPool(
        pool_name="leafiq_pool",
        pool_size=5,
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", 3306)),
        database=os.getenv("DB_NAME", "itea"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        autocommit=True,
        charset="utf8mb4",
        use_unicode=True,
    )


_pool: MySQLConnectionPool | None = None


def get_pool() -> MySQLConnectionPool:
    global _pool
    if _pool is None:
        _pool = _build_pool()
    return _pool


def get_connection():
    """Return a pooled connection (caller must close it)."""
    return get_pool().get_connection()


def execute_query(sql: str, params: tuple = ()) -> list[dict]:
    """
    Run a SELECT query and return rows as dicts.
    Raises on any DB error so callers can handle gracefully.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        cursor.close()
        log.info("query_executed", rows=len(rows), sql=sql[:120])
        return rows
    except Exception as exc:
        log.error("query_failed", error=str(exc), sql=sql[:120])
        raise
    finally:
        conn.close()


# ── Schema introspection ──────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def get_schema_summary() -> dict[str, list[dict]]:
    """
    Return a dict of {table_name: [column_info, ...]} for the entire DB.
    Cached after first load — restart to refresh.
    """
    sql = """
        SELECT
            TABLE_NAME,
            COLUMN_NAME,
            DATA_TYPE,
            IS_NULLABLE,
            COLUMN_KEY,
            COLUMN_COMMENT
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
        ORDER BY TABLE_NAME, ORDINAL_POSITION
    """
    rows = execute_query(sql)
    schema: dict[str, list] = {}
    for r in rows:
        tbl = r["TABLE_NAME"]
        schema.setdefault(tbl, []).append({
            "column": r["COLUMN_NAME"],
            "type": r["DATA_TYPE"],
            "nullable": r["IS_NULLABLE"] == "YES",
            "key": r["COLUMN_KEY"],
            "comment": r.get("COLUMN_COMMENT") or "",
        })
    return schema


def get_table_stats() -> list[dict]:
    """Row counts and sizes for every table."""
    sql = """
        SELECT
            TABLE_NAME AS table_name,
            TABLE_ROWS AS approx_rows,
            ROUND((DATA_LENGTH + INDEX_LENGTH) / 1024, 1) AS size_kb
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE()
        ORDER BY TABLE_ROWS DESC
    """
    return execute_query(sql)


def get_foreign_keys() -> list[dict]:
    """All FK relationships — used to build the schema graph."""
    sql = """
        SELECT
            kcu.TABLE_NAME        AS from_table,
            kcu.COLUMN_NAME       AS from_col,
            kcu.REFERENCED_TABLE_NAME  AS to_table,
            kcu.REFERENCED_COLUMN_NAME AS to_col
        FROM information_schema.KEY_COLUMN_USAGE kcu
        JOIN information_schema.TABLE_CONSTRAINTS tc
          ON kcu.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
         AND kcu.TABLE_SCHEMA    = tc.TABLE_SCHEMA
        WHERE tc.CONSTRAINT_TYPE = 'FOREIGN KEY'
          AND kcu.TABLE_SCHEMA   = DATABASE()
        ORDER BY kcu.TABLE_NAME, kcu.COLUMN_NAME
    """
    return execute_query(sql)


# ── Health check ──────────────────────────────────────────────────────────────

def health_check() -> dict:
    try:
        rows = execute_query("SELECT 1 AS ok")
        return {"status": "ok", "connected": True}
    except Exception as e:
        return {"status": "error", "connected": False, "detail": str(e)}
