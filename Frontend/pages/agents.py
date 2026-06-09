"""
Frontend/pages/agents.py
Agent Monitor — inspect the last LangGraph workflow run in detail.
"""
import streamlit as st
import json
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar, agent_trace

st.set_page_config(page_title="Agent Monitor · LeafIQ", page_icon="🤖", layout="wide")
init_session()
require_auth()
render_sidebar("agents")

st.title("🤖 Agent Monitor")
st.caption("Inspect LangGraph workflow traces — for developers and administrators.")

state = st.session_state.get("last_workflow_state")

if not state:
    st.info("No workflow run yet. Go to **Chat Assistant** and ask a question first.")
    if st.button("Go to Chat"):
        st.switch_page("pages/chat.py")
    st.stop()

# ── Latency breakdown ─────────────────────────────────────────────────────────
st.subheader("⏱️ Stage latencies")
latency = state.get("latency_ms", {})
stages = ["intent", "schema", "sql", "validator", "execution", "response"]
labels = ["🎯 Intent", "📐 Schema", "🧩 SQL Gen", "✅ Validator", "⚡ Execution", "💬 Response"]

cols = st.columns(len(stages))
for col, stage, label in zip(cols, stages, labels):
    ms = latency.get(stage, 0)
    col.metric(label, f"{ms} ms")

total = state.get("total_latency_ms", 0)
st.caption(f"Total end-to-end: **{total} ms**")

st.divider()

# ── Agent outputs ─────────────────────────────────────────────────────────────
col1, col2 = st.columns(2)

with col1:
    st.subheader("🎯 Intent Agent")
    intent = state.get("intent", {})
    st.json({k: v for k, v in intent.items() if k != "_raw"})

    st.subheader("📐 Schema Agent")
    schema_info = state.get("schema_info", {})
    st.json({k: v for k, v in schema_info.items() if k != "_raw"})

with col2:
    st.subheader("🧩 SQL Agent")
    sql_result = state.get("sql_result", {})
    st.code(sql_result.get("sql", ""), language="sql")
    with st.expander("Full SQL agent explanation"):
        st.text(sql_result.get("explanation", ""))

    st.subheader("✅ Validator")
    validation = state.get("validation", {})
    valid = validation.get("valid", False)
    safe = validation.get("safe_to_run", False)
    st.write(f"Valid: {'✅' if valid else '❌'}  |  Safe to run: {'✅' if safe else '❌'}")
    issues = validation.get("issues", [])
    if issues:
        for issue in issues:
            st.warning(issue)

st.divider()

# ── Execution results ─────────────────────────────────────────────────────────
st.subheader("⚡ Execution")
rows = state.get("db_rows", [])
st.write(f"Rows returned: **{state.get('row_count', len(rows))}**")
if rows:
    import pandas as pd
    st.dataframe(pd.DataFrame(rows[:50]), use_container_width=True, hide_index=True)

st.divider()

# ── Final answer ──────────────────────────────────────────────────────────────
st.subheader("💬 Final Answer")
st.markdown(state.get("answer", state.get("final_answer", "")))

# ── Raw state dump ────────────────────────────────────────────────────────────
with st.expander("🔍 Raw workflow state (JSON)"):
    safe_state = {k: v for k, v in state.items() if k not in ("db_rows",)}
    st.json(safe_state)
