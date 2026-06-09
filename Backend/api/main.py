"""
Backend/api/main.py
FastAPI gateway — exposes REST + streaming SSE endpoints consumed by Streamlit.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime, timedelta
from typing import AsyncGenerator, Optional

import structlog
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from Backend.core.config import settings
from Backend.db.connection import (
    execute_query,
    get_schema_summary,
    get_table_stats,
    get_foreign_keys,
    health_check,
)
from Backend.workflow.graph import run_workflow

log = structlog.get_logger()

app = FastAPI(
    title="LeafIQ Enterprise API",
    description="AI-powered bought-leaf management analytics",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Auth (simple JWT) ─────────────────────────────────────────────────────────

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")

# In production replace with DB lookup
DEMO_USERS = {
    "admin": {"password": pwd_context.hash("admin123"), "role": "admin"},
    "analyst": {"password": pwd_context.hash("analyst123"), "role": "analyst"},
}


def create_access_token(data: dict) -> str:
    expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({**data, "exp": expire}, settings.SECRET_KEY, algorithm="HS256")


async def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
        username: str = payload.get("sub")
        if not username:
            raise HTTPException(status_code=401, detail="Invalid token")
        return {"username": username, "role": payload.get("role", "analyst")}
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


# ── Schemas ───────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    question: str
    session_id: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    sql: str
    rows: list
    row_count: int
    intent: dict
    schema_info: dict
    validation: dict
    latency_ms: dict
    total_latency_ms: int
    session_id: str


# ── Auth endpoints ─────────────────────────────────────────────────────────────

@app.post("/auth/token")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = DEMO_USERS.get(form_data.username)
    if not user or not pwd_context.verify(form_data.password, user["password"]):
        raise HTTPException(status_code=400, detail="Incorrect credentials")
    token = create_access_token({"sub": form_data.username, "role": user["role"]})
    return {"access_token": token, "token_type": "bearer", "role": user["role"]}


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    db = health_check()
    return {"api": "ok", "db": db, "model": settings.GROQ_MODEL}


# ── Chat (synchronous) ────────────────────────────────────────────────────────

@app.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    current_user: dict = Depends(get_current_user),
):
    session_id = req.session_id or str(uuid.uuid4())
    log.info("chat_request", user=current_user["username"], question=req.question[:80])

    state = await asyncio.get_event_loop().run_in_executor(
        None, run_workflow, req.question, session_id
    )

    return ChatResponse(
        answer=state["final_answer"],
        sql=state["sql_result"].get("sql", ""),
        rows=state["db_rows"][:100],
        row_count=len(state["db_rows"]),
        intent=state["intent"],
        schema_info=state["schema_info"],
        validation=state["validation"],
        latency_ms=state["latency_ms"],
        total_latency_ms=state["total_latency_ms"],
        session_id=session_id,
    )


# ── Chat (SSE streaming) ───────────────────────────────────────────────────────

@app.get("/chat/stream")
async def chat_stream(
    question: str,
    session_id: str = "",
    current_user: dict = Depends(get_current_user),
):
    """
    Server-Sent Events endpoint so Streamlit can show agent progress live.
    Emits: stage_start, stage_done, answer, done
    """
    sid = session_id or str(uuid.uuid4())

    async def event_stream() -> AsyncGenerator[str, None]:
        stages = ["intent", "schema", "sql", "validator", "execution", "response"]

        def sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        yield sse("session", {"session_id": sid})

        loop = asyncio.get_event_loop()
        state = await loop.run_in_executor(None, run_workflow, question, sid)

        for stage in stages:
            ms = state.get("latency_ms", {}).get(stage, 0)
            yield sse("stage_done", {"stage": stage, "ms": ms})
            await asyncio.sleep(0.01)

        yield sse("sql", {"sql": state["sql_result"].get("sql", "")})
        yield sse("rows", {"count": len(state["db_rows"]), "preview": state["db_rows"][:10]})
        yield sse("answer", {"text": state["final_answer"]})
        yield sse("done", {"total_ms": state["total_latency_ms"]})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# ── Schema endpoints ──────────────────────────────────────────────────────────

@app.get("/schema/tables")
async def list_tables(current_user: dict = Depends(get_current_user)):
    schema = get_schema_summary()
    stats = {r["table_name"]: r for r in get_table_stats()}
    result = []
    for tbl, cols in schema.items():
        s = stats.get(tbl, {})
        result.append({
            "table": tbl,
            "column_count": len(cols),
            "approx_rows": s.get("approx_rows", 0),
            "size_kb": s.get("size_kb", 0),
        })
    return sorted(result, key=lambda x: -(x["approx_rows"] or 0))


@app.get("/schema/table/{table_name}")
async def table_detail(
    table_name: str,
    current_user: dict = Depends(get_current_user),
):
    schema = get_schema_summary()
    if table_name not in schema:
        raise HTTPException(status_code=404, detail="Table not found")
    return {"table": table_name, "columns": schema[table_name]}


@app.get("/schema/relationships")
async def schema_relationships(current_user: dict = Depends(get_current_user)):
    return {"relationships": get_foreign_keys()}


# ── Analytics endpoints ───────────────────────────────────────────────────────

@app.get("/analytics/leaf-supply-summary")
async def leaf_supply_summary(current_user: dict = Depends(get_current_user)):
    sql = """
        SELECT
            DATE_FORMAT(SupplyDate, '%Y-%m') AS month,
            SUM(NetWeight)                   AS total_kg,
            COUNT(*)                         AS deliveries,
            COUNT(DISTINCT supplier_idSupplier) AS suppliers
        FROM greenleafsupply
        WHERE Status = 1
          AND SupplyDate >= DATE_SUB(CURDATE(), INTERVAL 12 MONTH)
        GROUP BY DATE_FORMAT(SupplyDate, '%Y-%m')
        ORDER BY month
        LIMIT 24
    """
    return {"data": execute_query(sql)}


@app.get("/analytics/top-suppliers")
async def top_suppliers(
    limit: int = 10,
    current_user: dict = Depends(get_current_user),
):
    sql = f"""
        SELECT
            s.idSupplier,
            s.FullName          AS supplier_name,
            r.Name              AS route,
            SUM(g.NetWeight)    AS total_kg,
            COUNT(g.idGreenLeafSupply) AS delivery_count,
            AVG(g.NetWeight)    AS avg_kg_per_delivery
        FROM greenleafsupply g
        JOIN supplier s ON g.supplier_idSupplier = s.idSupplier
        LEFT JOIN route r ON s.Route_idRoute = r.idRoute
        WHERE g.Status = 1
          AND g.SupplyDate >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
        GROUP BY s.idSupplier, s.FullName, r.Name
        ORDER BY total_kg DESC
        LIMIT {min(limit, 50)}
    """
    return {"data": execute_query(sql)}


@app.get("/analytics/route-performance")
async def route_performance(current_user: dict = Depends(get_current_user)):
    sql = """
        SELECT
            r.Name              AS route,
            SUM(g.NetWeight)    AS total_kg,
            COUNT(DISTINCT g.supplier_idSupplier) AS active_suppliers,
            COUNT(*)            AS deliveries
        FROM greenleafsupply g
        JOIN route r ON g.supplier_idSupplier IN (
            SELECT idSupplier FROM supplier WHERE Route_idRoute = r.idRoute
        )
        WHERE g.Status = 1
          AND g.SupplyDate >= DATE_SUB(CURDATE(), INTERVAL 1 MONTH)
        GROUP BY r.Name
        ORDER BY total_kg DESC
        LIMIT 20
    """
    return {"data": execute_query(sql)}


@app.get("/analytics/kpis")
async def kpis(current_user: dict = Depends(get_current_user)):
    queries = {
        "total_suppliers": "SELECT COUNT(*) AS v FROM supplier WHERE Status=1",
        "this_month_kg": """
            SELECT COALESCE(SUM(NetWeight),0) AS v FROM greenleafsupply
            WHERE Status=1 AND MONTH(SupplyDate)=MONTH(CURDATE())
            AND YEAR(SupplyDate)=YEAR(CURDATE())""",
        "last_month_kg": """
            SELECT COALESCE(SUM(NetWeight),0) AS v FROM greenleafsupply
            WHERE Status=1 AND MONTH(SupplyDate)=MONTH(CURDATE()-INTERVAL 1 MONTH)
            AND YEAR(SupplyDate)=YEAR(CURDATE()-INTERVAL 1 MONTH)""",
        "active_routes": "SELECT COUNT(*) AS v FROM route WHERE Status=1",
        "active_agents": "SELECT COUNT(*) AS v FROM agent WHERE Status=1",
    }
    result = {}
    for key, sql in queries.items():
        try:
            rows = execute_query(sql)
            result[key] = rows[0]["v"] if rows else 0
        except Exception:
            result[key] = None
    return result


# ── Query history ──────────────────────────────────────────────────────────────
# In production persist to DB; here stored in-process memory for demo

_query_history: list[dict] = []


@app.get("/history")
async def get_history(
    limit: int = 50,
    current_user: dict = Depends(get_current_user),
):
    return {"history": _query_history[-limit:][::-1]}


@app.post("/history")
async def add_history(entry: dict, current_user: dict = Depends(get_current_user)):
    _query_history.append({**entry, "user": current_user["username"], "ts": datetime.utcnow().isoformat()})
    return {"ok": True}
