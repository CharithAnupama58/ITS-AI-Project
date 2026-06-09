"""
tests/integration/test_workflow.py
Integration tests for the LangGraph workflow.
Run: pytest tests/integration/test_workflow.py -v
Requires: GROQ_API_KEY set, MySQL running
"""
import pytest
from unittest.mock import patch, MagicMock


# ── Mock DB so tests run without MySQL ────────────────────────────────────────

MOCK_ROWS = [
    {"supplier_name": "Uva Highland Co.", "total_kg": 4820},
    {"supplier_name": "Nuwara Estates", "total_kg": 4105},
]

MOCK_SCHEMA = {
    "supplier": [
        {"column": "idSupplier", "type": "int", "nullable": False, "key": "PRI", "comment": ""},
        {"column": "FullName", "type": "varchar", "nullable": False, "key": "", "comment": ""},
        {"column": "Route_idRoute", "type": "int", "nullable": True, "key": "MUL", "comment": ""},
    ],
    "greenleafsupply": [
        {"column": "idGreenLeafSupply", "type": "int", "nullable": False, "key": "PRI", "comment": ""},
        {"column": "NetWeight", "type": "decimal", "nullable": True, "key": "", "comment": ""},
        {"column": "SupplyDate", "type": "date", "nullable": True, "key": "", "comment": ""},
        {"column": "supplier_idSupplier", "type": "int", "nullable": False, "key": "MUL", "comment": ""},
    ],
}


@pytest.fixture(autouse=True)
def mock_db():
    with patch("Backend.db.connection.execute_query", return_value=MOCK_ROWS), \
         patch("Backend.db.connection.get_schema_summary", return_value=MOCK_SCHEMA):
        yield


@pytest.fixture(autouse=True)
def mock_groq():
    """Mock Groq API to avoid real calls in CI."""
    import json

    class FakeMessage:
        def __init__(self, content):
            self.content = content

    class FakeLLM:
        def invoke(self, messages):
            # Return plausible responses per agent
            last = messages[-1].content
            if "intent" in last.lower() or "classify" in last.lower():
                return FakeMessage('{"intent":"analytical_query","entities":["supplier","greenleafsupply"],"time_range":null,"confidence":0.95}')
            elif "tables" in last.lower() and "join" in last.lower():
                return FakeMessage('{"tables":["supplier","greenleafsupply"],"join_hints":["supplier.idSupplier = greenleafsupply.supplier_idSupplier"],"filter_cols":["SupplyDate","NetWeight"]}')
            elif "validate" in last.lower():
                return FakeMessage('{"valid":true,"issues":[],"safe_to_run":true}')
            elif "SELECT" in last.upper():
                return FakeMessage("Here is the query:\n```sql\nSELECT s.FullName, SUM(g.NetWeight) AS total_kg FROM supplier s JOIN greenleafsupply g ON s.idSupplier = g.supplier_idSupplier GROUP BY s.idSupplier ORDER BY total_kg DESC LIMIT 10;\n```")
            else:
                return FakeMessage("The top suppliers by leaf volume are Uva Highland Co. (4,820 kg) and Nuwara Estates (4,105 kg).")

    with patch("Backend.agents.agents._llm", return_value=FakeLLM()):
        yield


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_intent_agent():
    from Backend.agents.agents import intent_agent
    result = intent_agent("Which suppliers delivered the most leaf this month?")
    assert "intent" in result
    assert result["intent"] == "analytical_query"


def test_schema_agent():
    from Backend.agents.agents import schema_agent
    result = schema_agent("top suppliers by volume", ["supplier", "greenleafsupply"])
    assert "tables" in result
    assert "supplier" in result["tables"]


def test_sql_agent():
    from Backend.agents.agents import sql_agent
    schema_info = {
        "tables": ["supplier", "greenleafsupply"],
        "join_hints": ["supplier.idSupplier = greenleafsupply.supplier_idSupplier"],
    }
    intent = {"intent": "analytical_query", "time_range": None}
    result = sql_agent("Top suppliers by volume", schema_info, intent)
    assert "sql" in result
    assert "SELECT" in result["sql"].upper()


def test_validator_blocks_write():
    from Backend.agents.agents import validator_agent
    result = validator_agent("DELETE FROM supplier WHERE 1=1")
    assert result["safe_to_run"] is False


def test_validator_passes_select():
    from Backend.agents.agents import validator_agent
    result = validator_agent("SELECT FullName FROM supplier LIMIT 10")
    assert result.get("valid") is True


def test_full_workflow():
    from Backend.workflow.graph import run_workflow
    state = run_workflow("Who are the top suppliers by leaf volume?", "test-session")
    assert state["final_answer"]
    assert state["total_latency_ms"] >= 0
    assert "intent" in state
    assert state["intent"].get("intent") == "analytical_query"


def test_workflow_returns_rows():
    from Backend.workflow.graph import run_workflow
    state = run_workflow("Show me all suppliers", "test-session-2")
    # db rows come from mock
    assert isinstance(state["db_rows"], list)
