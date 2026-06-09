"""
Backend/db/schema_loader.py

Loads the full 125-table / 1,485-column schema from the CSV at startup.
This is the single source of truth for column names — prevents LLM hallucination.

Key responsibilities:
  1. Build schema dict from CSV (no DB connection needed)
  2. find_tables_by_keyword()  — smart table selection for Schema Agent
  3. build_schema_context()    — formatted prompt block for SQL Agent
  4. validate_sql_columns()    — column existence check for Validator
  5. get_join_hint()           — FK-based join suggestion
"""
from __future__ import annotations

import os
import re
import csv
from functools import lru_cache
from pathlib import Path
from typing import Optional

import structlog

log = structlog.get_logger()

# ── Path to CSV ───────────────────────────────────────────────────────────────
_CSV_PATH = Path(__file__).parent.parent.parent / "data" / "schema.csv"

# ── Domain keyword → table mapping (business language to table names) ─────────
DOMAIN_KEYWORD_MAP: dict[str, list[str]] = {
    # Leaf supply
    "supplier":        ["supplier", "greenleafsupply", "leaf_supplier_details"],
    "leaf":            ["greenleafsupply", "leaftype", "gleafsupply_has_weightdeduction", "ownleaf"],
    "supply":          ["greenleafsupply", "gleafsupply_has_weightdeduction"],
    "weight":          ["greenleafsupply", "gleafsupply_has_weightdeduction", "weighttypededuction"],
    "deduction":       ["isues", "weighttypededuction", "gleafsupply_has_weightdeduction",
                        "payordersavingdeduction", "subissuestype", "mainissuestype"],
    "addition":        ["paymentaddition", "subaddditontype", "mainadditiontype", "extrapayments"],
    "payment":         ["paymentaddition", "payordersavingdeduction", "processinfo",
                        "processsettings", "proceedsettings", "processhistory"],
    "saving":          ["payordersavingdeduction", "savingsubdeduction", "savingmaindeduction"],
    "loan":            ["isues", "subissuestype", "mainissuestype"],
    "advance":         ["isues", "subissuestype"],
    "issue":           ["isues", "isuessuspend", "subissuestype", "mainissuestype"],
    # Route / agent
    "route":           ["route", "routeprocesshistory", "leafcount"],
    "agent":           ["agent", "agentb", "agenttrans", "agentcalctrans", "agenttrtype"],
    "collector":       ["agent", "route", "supplier"],
    # Process / payment run
    "process":         ["processinfo", "processsettings", "proceedsettings",
                        "processhistory", "routeprocesshistory", "fullprocesshistory"],
    "rate":            ["processsettings", "proceedsettings", "routeprocesshistory",
                        "route", "supplier", "leaftype"],
    "month":           ["processinfo", "processsettings", "greenleafsupply"],
    # Geography
    "factory":         ["factory", "leaf_supplier_details_has_factory"],
    "location":        ["location", "leaf_supplier_details"],
    "district":        ["district", "leaf_supplier_details"],
    "division":        ["ds_division", "gs_division", "ti_division"],
    # Finance
    "bank":            ["bank", "bankcategory", "bankgroup", "bankgroup_has_bank",
                        "corporatebankdtl"],
    "transport":       ["transporttypes", "supplier_has_transporttypes", "isues"],
    # Reference tables
    "leaftype":        ["leaftype"],
    "company":         ["company", "organization"],
    "user":            ["user", "userrole", "accessusers"],
    "land":            ["leaf_supplier_details", "landtype", "land_owner"],
    "society":         ["teasociety", "leaf_supplier_details"],
    "price":           ["processsettings", "proceedsettings", "itempricelist"],
    "item":            ["item", "currentitem", "itempricelist", "grntransaction"],
    "audit":           ["auditsheet", "accessusers"],
    "passbook":        ["passbook", "supplier_has_passbook"],
    "chat":            ["chat", "news"],
    "nfc":             ["nfc"],
    "app":             ["appkey", "apppin", "appreg", "supplier_app_connect", "fb_user",
                        "fb_phone_user"],
}

# ── Plain-English → exact column mapping (stops common hallucinations) ────────
DOMAIN_GLOSSARY: dict[str, str] = {
    # supplier
    "supplier name":         "supplier.FullName",
    "supplier full name":    "supplier.FullName",
    "supplier id":           "supplier.idSupplier",
    "supplier status":       "supplier.Status",
    "active supplier":       "supplier.Status = 1",
    "supplier nic":          "supplier.Nic",
    "supplier address":      "supplier.Address",
    "supplier contact":      "supplier.Contact",
    "supplier phone":        "supplier.Tp1",
    "supplier route":        "supplier.Route_idRoute",
    "supplier bank":         "supplier.bank_idBank",
    "supplier agent":        "supplier.agent_idAgent",
    "leaf rate normal":      "supplier.LeafRateNormal / processsettings.LeafRateNormal",
    "leaf rate a":           "supplier.LeafRateA",
    "leaf rate b":           "supplier.LeafRateB",

    # greenleafsupply
    "leaf weight":           "greenleafsupply.NetWeight",
    "net weight":            "greenleafsupply.NetWeight",
    "gross weight":          "greenleafsupply.Gross",
    "full weight":           "greenleafsupply.FullWeight",
    "supply date":           "greenleafsupply.SupplyDate",
    "bag weight":            "greenleafsupply.BagWeight",
    "bag count":             "greenleafsupply.Bag",
    "total deduction":       "greenleafsupply.TotDeduction",
    "leaf addition":         "greenleafsupply.LeafTransactionAddtion",
    "leaf deduction":        "greenleafsupply.LeafTransactionDeduction",
    "is validated":          "greenleafsupply.IsValidate",
    "is confirmed":          "greenleafsupply.IsConfirm",

    # route
    "route name":            "route.Name",
    "route id":              "route.idRoute",
    "route rate":            "route.NormalRatekg",
    "route super rate":      "route.SuperRatekg",
    "route status":          "route.Status",

    # agent
    "agent name":            "agent.Name",
    "agent id":              "agent.idAgent",
    "agent rate":            "agent.RatePerkg",
    "agent status":          "agent.Status",

    # isues (deductions)
    "deduction amount":      "isues.isuesValue",
    "issue value":           "isues.isuesValue",
    "issue balance":         "isues.Balance",
    "issue date":            "isues.isuesDate",
    "instalment amount":     "isues.InstalmentAmount",
    "issue type":            "subissuestype.Name",

    # paymentaddition
    "addition amount":       "paymentaddition.AdditionValue",
    "addition date":         "paymentaddition.AdditionDate",
    "addition balance":      "paymentaddition.Balance",
    "addition type":         "subaddditontype.Name",

    # payordersavingdeduction
    "saving amount":         "payordersavingdeduction.PayOrderSavingValue",
    "saving date":           "payordersavingdeduction.PayOrderSavingDate",
    "saving balance":        "payordersavingdeduction.Balance",
    "saving type":           "savingsubdeduction.Name",

    # processinfo
    "payment run":           "processinfo.idProcessInfo",
    "process date":          "processinfo.Date",
    "process status":        "processinfo.Status",

    # processsettings / proceedsettings
    "leaf from":             "processsettings.LeafFrom",
    "leaf to":               "processsettings.LeafTo",
    "effective from":        "processsettings.EffectiveFrom",
    "effective to":          "processsettings.EffectiveTo",

    # weighttypededuction
    "weight deduction name": "weighttypededuction.Name",
    "weight deduction kg":   "gleafsupply_has_weightdeduction.LeafKg",

    # leaftype
    "leaf type name":        "leaftype.Name",
    "is normal leaf":        "leaftype.IsNormal = 1",
    "is a leaf":             "leaftype.IsA = 1",
    "is b leaf":             "leaftype.IsB = 1",

    # location / geography
    "location name":         "location.Name" if False else "location (no Name col — use idLocation)",
    "district name":         "district.Name",
    "factory name":          "factory.Name",

    # bank
    "bank name":             "bank.Name",
    "bank account":          "supplier.BankAC",
}


# ── Schema loader ─────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def load_schema() -> dict[str, list[dict]]:
    """
    Load full schema from CSV. Returns:
    {
      "supplier": [
        {"column": "idSupplier", "type": "int", "nullable": False, "key": "PRI"},
        ...
      ],
      ...
    }
    Cached for the lifetime of the process.
    """
    path = _CSV_PATH
    if not path.exists():
        log.warning("schema_csv_not_found", path=str(path))
        return {}

    schema: dict[str, list[dict]] = {}
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            tbl = row["TABLE_NAME"].strip().lower()
            key_val = row.get("COLUMN_KEY", "") or ""
            if key_val == "nan":
                key_val = ""
            schema.setdefault(tbl, []).append({
                "column":   row["COLUMN_NAME"].strip(),
                "type":     row["DATA_TYPE"].strip(),
                "nullable": row["IS_NULLABLE"].strip() == "YES",
                "key":      key_val.strip(),
            })

    log.info("schema_loaded", tables=len(schema),
             columns=sum(len(v) for v in schema.values()))
    return schema


def get_all_tables() -> list[str]:
    return sorted(load_schema().keys())


def get_columns(table: str) -> list[dict]:
    """Return column list for a table (case-insensitive lookup)."""
    return load_schema().get(table.lower(), [])


def table_exists(table: str) -> bool:
    return table.lower() in load_schema()


# ── Table finder ──────────────────────────────────────────────────────────────

def find_tables_by_keyword(question: str, entities: list[str]) -> list[str]:
    """
    Given a question and entity list from the Intent Agent, return
    the most relevant table names (max 8) to keep prompt tokens low.

    Strategy:
      1. Direct entity match (entity name == table name)
      2. Domain keyword map lookup
      3. Column-name substring search as fallback
    """
    schema = load_schema()
    found: set[str] = set()
    q_lower = question.lower()

    # 1. Direct entity → table match
    for entity in entities:
        e = entity.lower().replace(" ", "")
        if e in schema:
            found.add(e)
        # common aliases
        aliases = {
            "leaf": "greenleafsupply",
            "supply": "greenleafsupply",
            "leafsupply": "greenleafsupply",
            "deduction": "isues",
            "addition": "paymentaddition",
            "saving": "payordersavingdeduction",
            "process": "processinfo",
            "payment": "processinfo",
        }
        if e in aliases and aliases[e] in schema:
            found.add(aliases[e])

    # 2. Keyword map lookup against question text
    for keyword, tables in DOMAIN_KEYWORD_MAP.items():
        if keyword in q_lower:
            for t in tables:
                if t in schema:
                    found.add(t)

    # 3. Fallback: scan column names for words in the question
    if len(found) < 2:
        words = set(re.findall(r"[a-z]{4,}", q_lower))
        for tbl, cols in schema.items():
            col_names_lower = " ".join(c["column"].lower() for c in cols)
            if any(w in col_names_lower for w in words):
                found.add(tbl)
                if len(found) >= 8:
                    break

    # Always include company filter table if any business table found
    if found and "company" not in found:
        found.add("company")

    result = list(found)[:8]
    log.info("tables_selected", tables=result, question=question[:60])
    return result


# ── Schema context builder ────────────────────────────────────────────────────

def build_schema_context(tables: list[str], include_fk_hints: bool = True) -> str:
    """
    Build a compact, exact schema block to inject into LLM prompts.
    Format:
      TABLE supplier
        idSupplier int PK
        FullName varchar
        Route_idRoute int FK
        ...
    """
    schema = load_schema()
    lines: list[str] = []

    for tbl in tables:
        tbl_lower = tbl.lower()
        cols = schema.get(tbl_lower, [])
        if not cols:
            continue
        lines.append(f"TABLE {tbl_lower}")
        for c in cols:
            key_tag = ""
            if c["key"] == "PRI":
                key_tag = " PK"
            elif c["key"] == "MUL":
                key_tag = " FK"
            null_tag = "" if c["nullable"] else " NOT NULL"
            lines.append(f"  {c['column']} {c['type']}{key_tag}{null_tag}")

        if include_fk_hints:
            # Derive join hints from FK column naming pattern: ref_idRefTable
            fk_cols = [c for c in cols if c["key"] == "MUL"]
            for fc in fk_cols:
                col = fc["column"]
                # Pattern: tablename_idTableName  e.g. supplier_idSupplier
                m = re.match(r"(\w+?)_id(\w+)", col, re.IGNORECASE)
                if m:
                    ref_tbl = m.group(2).lower()
                    if ref_tbl in schema:
                        pk_cols = [c["column"] for c in schema[ref_tbl] if c["key"] == "PRI"]
                        if pk_cols:
                            lines.append(
                                f"  -- JOIN {ref_tbl} ON {tbl_lower}.{col} = {ref_tbl}.{pk_cols[0]}"
                            )
        lines.append("")  # blank line between tables

    return "\n".join(lines)


# ── Join hint builder ─────────────────────────────────────────────────────────

def get_join_hints(tables: list[str]) -> list[str]:
    """
    Return explicit JOIN ON clauses for every FK relationship
    between the given tables.
    """
    schema = load_schema()
    table_set = set(t.lower() for t in tables)
    hints: list[str] = []

    for tbl in table_set:
        cols = schema.get(tbl, [])
        for c in cols:
            if c["key"] != "MUL":
                continue
            col = c["column"]
            m = re.match(r"(\w+?)_id(\w+)", col, re.IGNORECASE)
            if not m:
                continue
            ref_tbl = m.group(2).lower()
            if ref_tbl not in table_set:
                continue
            pk_cols = [x["column"] for x in schema.get(ref_tbl, []) if x["key"] == "PRI"]
            if pk_cols:
                hints.append(f"{tbl}.{col} = {ref_tbl}.{pk_cols[0]}")

    return hints


# ── Column validator ──────────────────────────────────────────────────────────

def validate_sql_columns(sql: str) -> tuple[bool, list[str]]:
    """
    Parse all  table.column  references from the SQL and verify each
    column exists in the schema dict.

    Returns (all_valid: bool, issues: list[str])
    Only checks explicit table.column references — bare column names are skipped
    (MySQL aliases, expressions etc. would cause false positives).
    """
    schema = load_schema()
    issues: list[str] = []

    # Find table.column patterns (skip SQL keywords, functions)
    sql_keywords = {
        "select", "from", "where", "join", "on", "and", "or", "not",
        "group", "order", "by", "having", "limit", "offset", "as",
        "inner", "left", "right", "outer", "cross", "distinct",
        "count", "sum", "avg", "min", "max", "coalesce", "ifnull",
        "date", "year", "month", "day", "now", "curdate", "interval",
    }

    # Match alias.column or table.column
    refs = re.findall(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\.\s*([a-zA-Z_][a-zA-Z0-9_]*)\b", sql)

    # Build alias → real table map from FROM / JOIN clauses
    alias_map: dict[str, str] = {}
    # Pattern: FROM/JOIN tablename [AS] alias
    for match in re.finditer(
        r"(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+(?:AS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)",
        sql, re.IGNORECASE
    ):
        real_tbl = match.group(1).lower()
        alias = match.group(2).lower()
        if alias not in sql_keywords:
            alias_map[alias] = real_tbl
            alias_map[real_tbl] = real_tbl  # also map real name to itself

    for tbl_or_alias, col in refs:
        tbl_or_alias_l = tbl_or_alias.lower()
        col_l = col.lower()

        if tbl_or_alias_l in sql_keywords or col_l in sql_keywords:
            continue

        # Resolve alias
        real_tbl = alias_map.get(tbl_or_alias_l, tbl_or_alias_l)

        if real_tbl not in schema:
            # Could be a subquery alias — skip rather than false-positive
            continue

        # Check column exists (case-insensitive)
        col_names_lower = [c["column"].lower() for c in schema[real_tbl]]
        if col_l not in col_names_lower:
            issues.append(
                f"Column `{col}` does not exist in table `{real_tbl}`. "
                f"Valid columns: {', '.join(c['column'] for c in schema[real_tbl][:8])}…"
            )

    return (len(issues) == 0, issues)


# ── Glossary lookup ───────────────────────────────────────────────────────────

def resolve_glossary(question: str) -> str:
    """
    Return a short glossary hint string for terms found in the question.
    Injected into the SQL Agent prompt to prevent common column name mistakes.
    """
    q_lower = question.lower()
    hints: list[str] = []
    for term, mapping in DOMAIN_GLOSSARY.items():
        if term in q_lower:
            hints.append(f'  "{term}" → {mapping}')
    return "\n".join(hints) if hints else ""
