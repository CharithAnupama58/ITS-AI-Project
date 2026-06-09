"""
Frontend/services/api_client.py
Thin wrapper around the FastAPI backend.
All pages import from here — never call httpx/requests directly.
"""
from __future__ import annotations

import os
from typing import Any, Optional

import httpx
import streamlit as st

API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000")
TIMEOUT = 120  # seconds — LLM calls can be slow on free tier


def _headers() -> dict:
    token = st.session_state.get("access_token", "")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _get(path: str, params: dict | None = None) -> Any:
    r = httpx.get(f"{API_BASE}{path}", headers=_headers(), params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def _post(path: str, data: dict) -> Any:
    r = httpx.post(f"{API_BASE}{path}", headers=_headers(), json=data, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


# ── Auth ──────────────────────────────────────────────────────────────────────

def login(username: str, password: str) -> dict:
    r = httpx.post(
        f"{API_BASE}/auth/token",
        data={"username": username, "password": password},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def health() -> dict:
    try:
        return _get("/health")
    except Exception as e:
        return {"api": "error", "detail": str(e)}


# ── Chat ──────────────────────────────────────────────────────────────────────

def ask(question: str, session_id: str = "") -> dict:
    return _post("/chat", {"question": question, "session_id": session_id})


# ── Schema ────────────────────────────────────────────────────────────────────

def list_tables() -> list:
    return _get("/schema/tables")


def table_detail(table_name: str) -> dict:
    return _get(f"/schema/table/{table_name}")


def schema_relationships() -> list:
    return _get("/schema/relationships").get("relationships", [])


# ── Analytics ─────────────────────────────────────────────────────────────────

def get_kpis() -> dict:
    return _get("/analytics/kpis")


def get_leaf_supply_summary() -> list:
    return _get("/analytics/leaf-supply-summary").get("data", [])


def get_top_suppliers(limit: int = 10) -> list:
    return _get("/analytics/top-suppliers", {"limit": limit}).get("data", [])


def get_route_performance() -> list:
    return _get("/analytics/route-performance").get("data", [])


# ── History ───────────────────────────────────────────────────────────────────

def get_history(limit: int = 50) -> list:
    return _get("/history", {"limit": limit}).get("history", [])


def save_history(entry: dict):
    try:
        _post("/history", entry)
    except Exception:
        pass  # non-critical
