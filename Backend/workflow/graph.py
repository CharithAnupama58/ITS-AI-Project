"""
Backend/workflow/graph.py
LangGraph state machine connecting the 5 agents into a pipeline.

Flow:
  intent_node → schema_node → sql_node → validator_node → execution_node → response_node
                                              ↓ (invalid)
                                         error_node
"""
from __future__ import annotations

import time
from typing import TypedDict, Annotated
import operator

from langgraph.graph import StateGraph, END

from Backend.agents.agents import (
    intent_agent,
    schema_agent,
    sql_agent,
    validator_agent,
    response_agent,
)
from Backend.db.connection import execute_query
import structlog

log = structlog.get_logger()


# ── Workflow state ─────────────────────────────────────────────────────────────

class WorkflowState(TypedDict):
    # Input
    question: str
    session_id: str

    # Agent outputs
    intent: dict
    schema_info: dict
    sql_result: dict
    validation: dict
    db_rows: list
    final_answer: str

    # Meta
    error: str
    latency_ms: dict          # per-stage latency
    total_latency_ms: int
    tokens_used: int


# ── Nodes ─────────────────────────────────────────────────────────────────────

def intent_node(state: WorkflowState) -> dict:
    t0 = time.perf_counter()
    result = intent_agent(state["question"])
    ms = int((time.perf_counter() - t0) * 1000)
    log.info("intent_node", intent=result.get("intent"), ms=ms)
    return {
        "intent": result,
        "latency_ms": {**state.get("latency_ms", {}), "intent": ms},
    }


def schema_node(state: WorkflowState) -> dict:
    t0 = time.perf_counter()
    entities = state["intent"].get("entities", [])
    result = schema_agent(state["question"], entities)
    ms = int((time.perf_counter() - t0) * 1000)
    log.info("schema_node", tables=result.get("tables"), ms=ms)
    return {
        "schema_info": result,
        "latency_ms": {**state.get("latency_ms", {}), "schema": ms},
    }


def sql_node(state: WorkflowState) -> dict:
    t0 = time.perf_counter()
    result = sql_agent(state["question"], state["schema_info"], state["intent"])
    ms = int((time.perf_counter() - t0) * 1000)
    log.info("sql_node", sql=result.get("sql", "")[:80], ms=ms)
    return {
        "sql_result": result,
        "latency_ms": {**state.get("latency_ms", {}), "sql": ms},
    }


def validator_node(state: WorkflowState) -> dict:
    t0 = time.perf_counter()
    sql = state["sql_result"].get("sql", "")
    result = validator_agent(sql)
    ms = int((time.perf_counter() - t0) * 1000)
    log.info("validator_node", valid=result.get("valid"), ms=ms)
    return {
        "validation": result,
        "latency_ms": {**state.get("latency_ms", {}), "validator": ms},
    }


def execution_node(state: WorkflowState) -> dict:
    t0 = time.perf_counter()
    sql = state["sql_result"].get("sql", "")
    try:
        rows = execute_query(sql)
    except Exception as e:
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "db_rows": [],
            "error": f"DB execution error: {str(e)}",
            "latency_ms": {**state.get("latency_ms", {}), "execution": ms},
        }
    ms = int((time.perf_counter() - t0) * 1000)
    log.info("execution_node", rows=len(rows), ms=ms)
    return {
        "db_rows": rows,
        "latency_ms": {**state.get("latency_ms", {}), "execution": ms},
    }


def response_node(state: WorkflowState) -> dict:
    t0 = time.perf_counter()
    answer = response_agent(
        state["question"],
        state["sql_result"].get("sql", ""),
        state["db_rows"],
    )
    ms = int((time.perf_counter() - t0) * 1000)
    total = sum(state.get("latency_ms", {}).values()) + ms
    log.info("response_node", ms=ms, total_ms=total)
    return {
        "final_answer": answer,
        "latency_ms": {**state.get("latency_ms", {}), "response": ms},
        "total_latency_ms": total,
    }


def error_node(state: WorkflowState) -> dict:
    issues = state.get("validation", {}).get("issues", [])
    return {
        "final_answer": (
            "I was unable to generate a safe query for your question. "
            f"Issues: {'; '.join(issues)}. Please rephrase or contact support."
        ),
        "db_rows": [],
        "error": "Validation failed",
    }


# ── Routing ───────────────────────────────────────────────────────────────────

def route_after_validation(state: WorkflowState) -> str:
    if state["validation"].get("safe_to_run", False):
        return "execution"
    return "error"


# ── Build graph ───────────────────────────────────────────────────────────────

def build_graph() -> StateGraph:
    g = StateGraph(WorkflowState)

    g.add_node("intent",    intent_node)
    g.add_node("schema",    schema_node)
    g.add_node("sql",       sql_node)
    g.add_node("validator", validator_node)
    g.add_node("execution", execution_node)
    g.add_node("response",  response_node)
    g.add_node("error",     error_node)

    g.set_entry_point("intent")

    g.add_edge("intent",    "schema")
    g.add_edge("schema",    "sql")
    g.add_edge("sql",       "validator")

    g.add_conditional_edges(
        "validator",
        route_after_validation,
        {"execution": "execution", "error": "error"},
    )

    g.add_edge("execution", "response")
    g.add_edge("response",  END)
    g.add_edge("error",     END)

    return g.compile()


# Singleton compiled graph
_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def run_workflow(question: str, session_id: str = "default") -> WorkflowState:
    """Entry point for the FastAPI layer."""
    graph = get_graph()
    initial_state: WorkflowState = {
        "question": question,
        "session_id": session_id,
        "intent": {},
        "schema_info": {},
        "sql_result": {},
        "validation": {},
        "db_rows": [],
        "final_answer": "",
        "error": "",
        "latency_ms": {},
        "total_latency_ms": 0,
        "tokens_used": 0,
    }
    return graph.invoke(initial_state)
