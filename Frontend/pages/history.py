"""
Frontend/pages/history.py
Query History page.
"""
import streamlit as st
import pandas as pd
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar, sql_block
from Frontend.services.api_client import get_history

st.set_page_config(page_title="History · LeafIQ", page_icon="🕑", layout="wide")
init_session()
require_auth()
render_sidebar("history")

st.title("🕑 Query History")
st.caption("All AI-generated queries in this session.")

try:
    history = get_history(limit=200)
except Exception as e:
    history = []
    st.warning(f"Could not load history: {e}")

if not history:
    st.info("No queries yet. Ask a question in Chat Assistant.")
    st.stop()

# ── Filter bar ────────────────────────────────────────────────────────────────
search = st.text_input("🔍 Filter questions", "")
if search:
    history = [h for h in history if search.lower() in h.get("question", "").lower()]

st.caption(f"{len(history)} queries")

# ── Table view ────────────────────────────────────────────────────────────────
df = pd.DataFrame(history)
display_cols = [c for c in ["ts", "user", "question", "row_count", "latency_ms", "session_id"] if c in df.columns]
st.dataframe(df[display_cols] if display_cols else df, use_container_width=True, hide_index=True)

# ── Detail view ───────────────────────────────────────────────────────────────
st.divider()
selected_idx = st.number_input("View query #", min_value=0, max_value=max(len(history)-1, 0), value=0)
if history:
    entry = history[selected_idx]
    st.write(f"**Question:** {entry.get('question', '')}")
    if entry.get("sql"):
        sql_block(entry["sql"], "SQL")
    st.caption(f"Rows: {entry.get('row_count', '?')} · Time: {entry.get('latency_ms', '?')} ms · Session: {entry.get('session_id', '')[:8]}")
