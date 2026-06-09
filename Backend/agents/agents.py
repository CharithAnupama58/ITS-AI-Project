"""
Backend/agents/agents.py
Five specialised agents that form the LangGraph workflow.

Stack:
  LLM  → Groq  llama-3.1-8b-instant
  Tools → direct MySQL via Backend/db/connection.py
"""
from __future__ import annotations

import json
import re
from typing import Any

from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage

from Backend.core.config import settings
from Backend.db.connection import get_schema_summary, execute_query

# ── Shared LLM ────────────────────────────────────────────────────────────────

def _llm(temperature: float = 0.0) -> ChatGroq:
    return ChatGroq(
        api_key=settings.GROQ_API_KEY,
        model=settings.GROQ_MODEL,
        temperature=temperature,
        max_tokens=1024,
    )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _schema_context(tables: list[str] | None = None) -> str:
    """Build a compact schema string for the LLM prompt."""
    schema = get_schema_summary()
    use_tables = tables or settings.KEY_TABLES
    lines = []
    for tbl in use_tables:
        if tbl not in schema:
            continue
        cols = ", ".join(
            f"{c['column']} ({c['type']}{'  PK' if c['key']=='PRI' else '  FK' if c['key']=='MUL' else ''})"
            for c in schema[tbl]
        )
        lines.append(f"  {tbl}: {cols}")
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    """Pull first JSON object from LLM output."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError(f"No JSON found in: {text[:200]}")
    return json.loads(m.group())


def _extract_sql(text: str) -> str:
    """Pull SQL from markdown fence or raw text."""
    m = re.search(r"```sql\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip()
    # Fallback: first SELECT / UPDATE / ... statement
    m2 = re.search(r"(SELECT\b.*?;)", text, re.DOTALL | re.IGNORECASE)
    if m2:
        return m2.group(1).strip()
    return text.strip()


# ── Agent 1: Intent Agent ─────────────────────────────────────────────────────

INTENT_SYSTEM = """You are an intent classifier for a Sri Lanka tea leaf management system.
Classify the user question into one of:
  - analytical_query   : aggregations, summaries, comparisons, trends
  - lookup_query       : fetch specific record(s) by id / name
  - schema_question    : questions about table structure
  - business_insight   : interpretive questions needing explanation
  - out_of_scope       : unrelated to the tea leaf database

Also extract:
  - entities: list of domain entities mentioned (supplier, route, agent, greenleafsupply, etc.)
  - time_range: any time period mentioned or null

Respond ONLY with valid JSON:
{"intent": "...", "entities": [...], "time_range": "...", "confidence": 0.0-1.0}"""


def intent_agent(question: str) -> dict:
    llm = _llm()
    resp = llm.invoke([
        SystemMessage(content=INTENT_SYSTEM),
        HumanMessage(content=question),
    ])
    result = _extract_json(resp.content)
    result["_raw"] = resp.content
    return result


# ── Agent 2: Schema Agent ─────────────────────────────────────────────────────

SCHEMA_SYSTEM = """You are a database schema expert for a Sri Lanka tea leaf management system built on MySQL.
Given a user question and a list of detected entities, identify the exact tables and columns needed.

The core domain:
- supplier: tea leaf suppliers (farmers)
- greenleafsupply: daily leaf deliveries with weight, date, leaftype, route
- route: collection routes
- agent: field agents / collectors
- processinfo + processsettings: monthly payment run configuration
- proceedsettings: rate settings per kg
- isues: deductions (loans, advances) against suppliers
- paymentaddition: additions to supplier payments
- payordersavingdeduction: savings deductions
- weighttypededuction: deduction types applied per supply (bag, moisture, etc.)
- leaftype: types of leaf (normal, A, B)
- factory, location, district: geographic hierarchy
- bank: bank payment details

Respond ONLY with valid JSON:
{"tables": [...], "join_hints": ["table1.col = table2.col", ...], "filter_cols": [...]}"""


def schema_agent(question: str, entities: list[str]) -> dict:
    llm = _llm()
    schema_ctx = _schema_context(entities if entities else None)
    prompt = f"""User question: {question}
Detected entities: {entities}

Available schema (key tables):
{schema_ctx}
"""
    resp = llm.invoke([
        SystemMessage(content=SCHEMA_SYSTEM),
        HumanMessage(content=prompt),
    ])
    result = _extract_json(resp.content)
    result["_raw"] = resp.content
    return result


# ── Agent 3: SQL Agent ────────────────────────────────────────────────────────

SQL_SYSTEM = """You are a MySQL expert generating safe, read-only SELECT queries
for a Sri Lanka tea leaf management system.

Rules:
1. ONLY generate SELECT statements — never INSERT/UPDATE/DELETE/DROP.
2. Always add LIMIT 1000 unless the user asks for a specific number.
3. Use table aliases for readability.
4. Dates stored as DATE or DATETIME — use DATE() for day comparisons.
5. SupplyDate in greenleafsupply is the actual leaf supply date (DATE type).
6. All monetary amounts (isuesValue, amount, etc.) are DECIMAL.
7. NetWeight in greenleafsupply is the actual kg delivered (after deductions).
8. supplier.Status = 1 means active supplier.
9. processinfo rows represent monthly payment runs.
10. Wrap the SQL in ```sql ... ``` fences.

Respond with a short explanation followed by the SQL."""


def sql_agent(question: str, schema_info: dict, intent: dict) -> dict:
    llm = _llm()
    tables = schema_info.get("tables", [])
    schema_ctx = _schema_context(tables)
    joins = "\n".join(schema_info.get("join_hints", []))

    prompt = f"""Question: {question}
Intent: {intent.get('intent')}
Time range: {intent.get('time_range')}

Relevant schema:
{schema_ctx}

Suggested joins:
{joins}

Generate a safe MySQL SELECT query."""

    resp = llm.invoke([
        SystemMessage(content=SQL_SYSTEM),
        HumanMessage(content=prompt),
    ])
    sql = _extract_sql(resp.content)
    return {"sql": sql, "explanation": resp.content, "_raw": resp.content}


# ── Agent 4: Validator Agent ──────────────────────────────────────────────────

VALIDATOR_SYSTEM = """You are a SQL safety validator for a production MySQL database.
Check the SQL for:
1. No data modification (INSERT/UPDATE/DELETE/DROP/TRUNCATE/ALTER).
2. No SLEEP, BENCHMARK, or other time-based injection.
3. No subqueries selecting from information_schema (blocked for security).
4. LIMIT clause present.
5. Syntactically plausible MySQL.

Respond ONLY with valid JSON:
{"valid": true/false, "issues": ["..."], "safe_to_run": true/false}"""


def validator_agent(sql: str) -> dict:
    llm = _llm()
    resp = llm.invoke([
        SystemMessage(content=VALIDATOR_SYSTEM),
        HumanMessage(content=f"Validate this SQL:\n{sql}"),
    ])
    result = _extract_json(resp.content)

    # Hard-code block for write operations regardless of LLM
    danger = ["insert ", "update ", "delete ", "drop ", "truncate ", "alter ", "create "]
    sql_lower = sql.lower()
    if any(kw in sql_lower for kw in danger):
        result["valid"] = False
        result["safe_to_run"] = False
        result["issues"] = result.get("issues", []) + ["Write operation detected — blocked"]

    return result


# ── Agent 5: Response Agent ───────────────────────────────────────────────────

RESPONSE_SYSTEM = """You are a business analyst assistant for a Sri Lanka tea leaf factory.
Given a user question, the SQL that was run, and the query results, write a clear,
professional answer in 2–4 sentences. Focus on business insights.

- Mention specific numbers from the results.
- If results are empty, say so and suggest why.
- Use kg for weights, LKR for monetary values if applicable.
- Do not repeat the SQL.
- End with one follow-up question the user might want to ask."""


def response_agent(question: str, sql: str, rows: list[dict]) -> str:
    llm = _llm(temperature=0.3)
    # Summarise rows to avoid token overrun
    preview = json.dumps(rows[:20], default=str, indent=2)
    total = len(rows)

    prompt = f"""User question: {question}
SQL executed: {sql}
Total rows returned: {total}
First rows:
{preview}

Write a business-friendly answer."""

    resp = llm.invoke([
        SystemMessage(content=RESPONSE_SYSTEM),
        HumanMessage(content=prompt),
    ])
    return resp.content
