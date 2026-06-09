"""
Frontend/pages/chat.py
ChatGPT-style AI assistant for querying the bought-leaf database.
"""
import streamlit as st
from Frontend.state.session import init_session, add_chat_message, clear_chat
from Frontend.components.common import require_auth, render_sidebar, sql_block, data_table
from Frontend.services.api_client import ask, save_history
import pandas as pd
import json

st.set_page_config(page_title="Chat · LeafIQ", page_icon="💬", layout="wide")
init_session()
require_auth()
render_sidebar("chat")

st.title("💬 Chat Assistant")
st.caption("Ask questions about your bought-leaf data in plain English.")

# ── Suggested questions ───────────────────────────────────────────────────────
st.markdown("**Suggested questions**")
cols = st.columns(3)
for i, q in enumerate(st.session_state.suggested_questions):
    if cols[i % 3].button(q, key=f"sugg_{i}", use_container_width=True):
        st.session_state["_pending_question"] = q

# ── Chat history display ──────────────────────────────────────────────────────
st.divider()

for msg in st.session_state.chat_history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("sql"):
            sql_block(msg["sql"])
        if msg.get("rows"):
            data_table(msg["rows"], label=f"{msg.get('row_count',0)} rows · {msg.get('total_latency_ms',0)} ms")
        if msg.get("intent"):
            st.caption(
                f"Intent: `{msg['intent'].get('intent','')}` · "
                f"Tables: `{', '.join(msg.get('schema_info',{}).get('tables',[]))}`"
            )

# ── Input ─────────────────────────────────────────────────────────────────────
user_input = st.chat_input("Ask about suppliers, leaf volumes, routes, payments…")

# Handle suggestion button clicks
if "_pending_question" in st.session_state:
    user_input = st.session_state.pop("_pending_question")

if user_input:
    # Show user message immediately
    with st.chat_message("user"):
        st.markdown(user_input)
    add_chat_message("user", user_input)

    # Call API with spinner
    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            try:
                resp = ask(user_input, st.session_state.get("current_session_id", ""))
                st.session_state.current_session_id = resp.get("session_id", "")

                answer = resp.get("answer", "No answer returned.")
                sql = resp.get("sql", "")
                rows = resp.get("rows", [])
                row_count = resp.get("row_count", 0)
                latency = resp.get("total_latency_ms", 0)
                intent = resp.get("intent", {})
                schema_info = resp.get("schema_info", {})

                st.markdown(answer)
                if sql:
                    sql_block(sql)
                if rows:
                    data_table(rows, label=f"{row_count} rows · {latency} ms")
                if intent:
                    st.caption(
                        f"Intent: `{intent.get('intent','')}` · "
                        f"Tables: `{', '.join(schema_info.get('tables',[]))}`"
                    )

                # Persist to session state and history API
                add_chat_message(
                    "assistant", answer,
                    sql=sql, rows=rows, row_count=row_count,
                    total_latency_ms=latency, intent=intent, schema_info=schema_info,
                )
                # Store in agent monitor
                st.session_state.last_workflow_state = resp

                save_history({
                    "question": user_input,
                    "sql": sql,
                    "row_count": row_count,
                    "latency_ms": latency,
                    "session_id": st.session_state.current_session_id,
                })

            except Exception as e:
                st.error(f"Error: {e}")
                add_chat_message("assistant", f"Sorry, an error occurred: {e}")

# ── Sidebar extras ────────────────────────────────────────────────────────────
with st.sidebar:
    st.divider()
    if st.button("🗑️ Clear conversation", use_container_width=True):
        clear_chat()
        st.rerun()

    if st.session_state.chat_history:
        history_text = "\n\n".join(
            f"**{m['role'].title()} [{m['ts']}]:** {m['content']}"
            for m in st.session_state.chat_history
        )
        st.download_button(
            "📥 Export conversation",
            data=history_text,
            file_name="leafiq_conversation.md",
            mime="text/markdown",
            use_container_width=True,
        )
