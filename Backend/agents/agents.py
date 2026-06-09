"""
Backend/agents/agents.py
Five specialised agents — now schema-grounded via schema_loader.py.

Key changes from v1:
  - _schema_context() replaced by build_schema_context() from schema_loader
    → uses exact column names from CSV, not guessed by LLM
  - schema_agent() uses find_tables_by_keyword() for smart table selection
  - sql_agent() gets glossary hints injected to prevent column name mistakes
  - validator_agent() adds a hard column-existence check via validate_sql_columns()
    → bad columns are caught BEFORE hitting MySQL
"""
from __future__ import annotations

import json
import re
from typing import Any

from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage

from Backend.core.config import settings
from Backend.db.schema_loader import (
    find_tables_by_keyword,
    build_schema_context,
    get_join_hints,
    validate_sql_columns,
    resolve_glossary,
)

import structlog
log = structlog.get_logger()


# ── Shared LLM ────────────────────────────────────────────────────────────────

def _llm(temperature: float = 0.0) -> ChatGroq:
    return ChatGroq(
        api_key=settings.GROQ_API_KEY,
        model=settings.GROQ_MODEL,
        temperature=temperature,
        max_tokens=1024,
    )


# ── Helpers ───────────────────────────────────────────────────────────────────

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
  - entities: list of domain entities mentioned. Use these exact names where possible:
    supplier, greenleafsupply, route, agent, processinfo, processsettings, proceedsettings,
    isues, paymentaddition, payordersavingdeduction, weighttypededuction, leaftype,
    factory, location, district, bank, user, company, routeprocesshistory,
    savingsubdeduction, savingmaindeduction, subissuestype, mainissuestype,
    subaddditontype, mainadditiontype, leaf_supplier_details, extrapayments,
    transporttypes, thirdpartycompany, suppliergroup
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
    log.info("intent_agent", intent=result.get("intent"), entities=result.get("entities"))
    return result


# ── Agent 2: Schema Agent ─────────────────────────────────────────────────────
# Now uses find_tables_by_keyword() from schema_loader — no more guessing tables

SCHEMA_SYSTEM = """You are a database schema expert for a Sri Lanka tea leaf management system.
You will be given a list of candidate tables with their EXACT column names from the real database.

Your job:
1. Pick only the tables actually needed to answer the question (max 6).
2. List the exact join conditions using the column names shown.
3. List the filter columns relevant to the question.

IMPORTANT: Use ONLY the column names shown in the schema below — do not invent column names.

Respond ONLY with valid JSON:
{"tables": [...], "join_hints": ["table1.col = table2.col", ...], "filter_cols": [...]}"""


def schema_agent(question: str, entities: list[str]) -> dict:
    llm = _llm()

    # Use keyword-based table finder — covers all 125 tables from CSV
    candidate_tables = find_tables_by_keyword(question, entities)

    # Build exact schema context from CSV
    schema_ctx = build_schema_context(candidate_tables, include_fk_hints=True)
    # Auto-derive join hints
    auto_joins = get_join_hints(candidate_tables)

    prompt = f"""User question: {question}
Detected entities: {entities}

Candidate tables with EXACT column names:
{schema_ctx}

Auto-detected join hints:
{chr(10).join(auto_joins) if auto_joins else 'None'}

Pick only the tables needed. Use ONLY the column names shown above."""

    resp = llm.invoke([
        SystemMessage(content=SCHEMA_SYSTEM),
        HumanMessage(content=prompt),
    ])
    result = _extract_json(resp.content)

    # Merge auto-detected joins with LLM suggestions
    llm_joins = result.get("join_hints", [])
    all_joins = list(dict.fromkeys(auto_joins + llm_joins))  # dedupe, auto-joins first
    result["join_hints"] = all_joins
    result["candidate_tables"] = candidate_tables  # store for debugging
    result["_raw"] = resp.content

    log.info("schema_agent", tables=result.get("tables"), joins=len(all_joins))
    return result


# ── Agent 3: SQL Agent ────────────────────────────────────────────────────────
# Now receives exact column names + glossary hints in every prompt

SQL_SYSTEM = """You are a MySQL expert generating safe, read-only SELECT queries
for a Sri Lanka tea leaf management system.

CRITICAL RULES — follow exactly:
1. ONLY generate SELECT statements — never INSERT/UPDATE/DELETE/DROP/TRUNCATE/ALTER.
2. Always add LIMIT 1000 unless the user specifies a different number.
3. Use short table aliases (s for supplier, g for greenleafsupply, r for route, etc.).
4. Use ONLY the column names provided in the schema below — never invent column names.
5. SupplyDate in greenleafsupply is DATE type — use DATE(SupplyDate) for comparisons.
6. NetWeight in greenleafsupply is the net kg after all weight deductions.
7. Gross in greenleafsupply is gross weight before deductions.
8. supplier.Status = 1 means active supplier.
9. Status = 1 means active record in most tables.
10. processinfo rows represent monthly payment runs.
11. isues.isuesValue is the deduction/loan amount (NOT 'amount' or 'value').
12. paymentaddition.AdditionValue is the addition amount (NOT 'amount').
13. payordersavingdeduction.PayOrderSavingValue is the saving amount.
14. route.Name is the route name (NOT 'route_name' or 'RouteName').
15. agent.Name is the agent name (NOT 'agent_name' or 'AgentName').
16. supplier.FullName is the supplier name (NOT 'supplier_name' or 'Name').
17. Wrap the final SQL in ```sql ... ``` fences.

Respond with one short explanation sentence, then the SQL."""


def sql_agent(question: str, schema_info: dict, intent: dict) -> dict:
    llm = _llm()

    tables = schema_info.get("tables", [])
    if not tables:
        tables = schema_info.get("candidate_tables", [])

    # Exact schema context from CSV
    schema_ctx = build_schema_context(tables, include_fk_hints=True)
    joins = "\n".join(schema_info.get("join_hints", []))

    # Glossary hints prevent the most common hallucinations
    glossary = resolve_glossary(question)

    prompt = f"""Question: {question}
Intent: {intent.get('intent')}
Time range: {intent.get('time_range')}

EXACT schema (use ONLY these column names):
{schema_ctx}

Confirmed JOIN conditions:
{joins if joins else 'None — use schema FK hints above'}

Column name reminders for this question:
{glossary if glossary else 'None'}

Generate a safe MySQL SELECT query using ONLY the column names shown above."""

    resp = llm.invoke([
        SystemMessage(content=SQL_SYSTEM),
        HumanMessage(content=prompt),
    ])
    sql = _extract_sql(resp.content)
    log.info("sql_agent", sql=sql[:80])
    return {"sql": sql, "explanation": resp.content, "_raw": resp.content}


# ── Agent 4: Validator Agent ──────────────────────────────────────────────────
# Now has TWO layers: LLM safety check + hard column-existence check from CSV

VALIDATOR_SYSTEM = """You are a SQL safety validator for a production MySQL database.
Check the SQL for:
1. No data modification (INSERT/UPDATE/DELETE/DROP/TRUNCATE/ALTER/CREATE).
2. No SLEEP, BENCHMARK, or time-based injection attacks.
3. No subqueries on information_schema.
4. LIMIT clause present.
5. Syntactically plausible MySQL SELECT statement.

Respond ONLY with valid JSON:
{"valid": true/false, "issues": ["..."], "safe_to_run": true/false}"""


def validator_agent(sql: str) -> dict:
    llm = _llm()
    resp = llm.invoke([
        SystemMessage(content=VALIDATOR_SYSTEM),
        HumanMessage(content=f"Validate this SQL:\n{sql}"),
    ])

    try:
        result = _extract_json(resp.content)
    except Exception:
        result = {"valid": False, "issues": ["LLM validator returned unparseable output"], "safe_to_run": False}

    # Layer 1: hard-block write operations regardless of LLM verdict
    danger = ["insert ", "update ", "delete ", "drop ", "truncate ", "alter ", "create "]
    if any(kw in sql.lower() for kw in danger):
        result["valid"] = False
        result["safe_to_run"] = False
        result["issues"] = result.get("issues", []) + ["Write operation detected — blocked"]

    # Layer 2: column existence check against CSV schema (new)
    col_valid, col_issues = validate_sql_columns(sql)
    if not col_valid:
        result["valid"] = False
        result["safe_to_run"] = False
        result["issues"] = result.get("issues", []) + col_issues
        log.warning("validator_column_check_failed", issues=col_issues)
    else:
        log.info("validator_column_check_passed")

    return result


# ── Agent 5: Response Agent ───────────────────────────────────────────────────

RESPONSE_SYSTEM = """You are a business analyst assistant for a Sri Lanka tea leaf factory.
Given a user question, the SQL that was run, and the query results, write a clear,
professional answer in 2–4 sentences. Focus on business insights.

- Mention specific numbers from the results.
- Use kg for weights, LKR for monetary values where applicable.
- If results are empty, say so and suggest a likely reason.
- Do not repeat the SQL in your answer.
- End with one natural follow-up question the user might want to ask next."""


def response_agent(question: str, sql: str, rows: list[dict]) -> str:
    llm = _llm(temperature=0.3)
    preview = json.dumps(rows[:20], default=str, indent=2)
    total = len(rows)

    prompt = f"""User question: {question}
SQL executed: {sql}
Total rows returned: {total}
First rows (up to 20):
{preview}

Write a business-friendly answer."""

    resp = llm.invoke([
        SystemMessage(content=RESPONSE_SYSTEM),
        HumanMessage(content=prompt),
    ])
    return resp.content
