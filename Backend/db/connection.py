"""
Backend/db/connection.py
MySQL connection pool.
Schema introspection now delegates to schema_loader.py (CSV-first).
Live DB introspection is kept as a secondary path for table stats and FK graphs.
"""
from __future__ import annotations

import os
from functools import lru_cache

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
        database=os.getenv("DB_NAME", "bought_leaf_db"),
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
    return get_pool().get_connection()


def execute_query(sql: str, params: tuple = ()) -> list[dict]:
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


# ── Schema summary — CSV-first, DB fallback ───────────────────────────────────

def get_schema_summary() -> dict[str, list[dict]]:
    """
    Returns the full schema dict.
    Prefers the CSV-based schema_loader (always available, exact column names).
    Falls back to live DB introspection only if CSV is missing.
    """
    from Backend.db.schema_loader import load_schema
    csv_schema = load_schema()
    if csv_schema:
        return csv_schema
    # Fallback: live introspection
    log.warning("csv_schema_missing_falling_back_to_db")
    return _introspect_live_schema()


@lru_cache(maxsize=1)
def _introspect_live_schema() -> dict[str, list[dict]]:
    sql = """
        SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, IS_NULLABLE, COLUMN_KEY, COLUMN_COMMENT
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
        ORDER BY TABLE_NAME, ORDINAL_POSITION
    """
    rows = execute_query(sql)
    schema: dict[str, list] = {}
    for r in rows:
        tbl = r["TABLE_NAME"]
        schema.setdefault(tbl, []).append({
            "column":   r["COLUMN_NAME"],
            "type":     r["DATA_TYPE"],
            "nullable": r["IS_NULLABLE"] == "YES",
            "key":      r["COLUMN_KEY"],
            "comment":  r.get("COLUMN_COMMENT") or "",
        })
    return schema


# ── Table stats and FK graph (always live — need DB) ─────────────────────────

def get_table_stats() -> list[dict]:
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
    """
    FK relationships for the schema visualiser.
    Falls back to schema_loader's CSV-derived FK hints if DB unavailable.
    """
    try:
        sql = """
            SELECT
                kcu.TABLE_NAME              AS from_table,
                kcu.COLUMN_NAME             AS from_col,
                kcu.REFERENCED_TABLE_NAME   AS to_table,
                kcu.REFERENCED_COLUMN_NAME  AS to_col
            FROM information_schema.KEY_COLUMN_USAGE kcu
            JOIN information_schema.TABLE_CONSTRAINTS tc
              ON kcu.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
             AND kcu.TABLE_SCHEMA    = tc.TABLE_SCHEMA
            WHERE tc.CONSTRAINT_TYPE = 'FOREIGN KEY'
              AND kcu.TABLE_SCHEMA   = DATABASE()
            ORDER BY kcu.TABLE_NAME, kcu.COLUMN_NAME
        """
        return execute_query(sql)
    except Exception:
        # Derive from CSV FK column naming pattern
        from Backend.db.schema_loader import load_schema
        import re
        schema = load_schema()
        fks = []
        for tbl, cols in schema.items():
            for c in cols:
                if c["key"] != "MUL":
                    continue
                m = re.match(r"(\w+?)_id(\w+)", c["column"], re.IGNORECASE)
                if m:
                    ref_tbl = m.group(2).lower()
                    if ref_tbl in schema:
                        pk = next((x["column"] for x in schema[ref_tbl] if x["key"] == "PRI"), None)
                        if pk:
                            fks.append({
                                "from_table": tbl,
                                "from_col":   c["column"],
                                "to_table":   ref_tbl,
                                "to_col":     pk,
                            })
        return fks


# ── Health check ──────────────────────────────────────────────────────────────

def health_check() -> dict:
    try:
        execute_query("SELECT 1 AS ok")
        return {"status": "ok", "connected": True}
    except Exception as e:
        return {"status": "error", "connected": False, "detail": str(e)}
