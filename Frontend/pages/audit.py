"""
Frontend/pages/audit.py
Audit Logs page.
"""
import streamlit as st
import pandas as pd
from datetime import datetime
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar

st.set_page_config(page_title="Audit · LeafIQ", page_icon="🛡️", layout="wide")
init_session()
require_auth()
render_sidebar("audit")

st.title("🛡️ Audit Logs")
st.caption("User activity, queries, and system events.")

# In production stream from DB; here show session activity
chat_history = st.session_state.get("chat_history", [])

events = []
for msg in chat_history:
    if msg["role"] == "user":
        events.append({
            "Time": msg.get("ts", ""),
            "User": st.session_state.get("username", "?"),
            "Event": "Query submitted",
            "Detail": msg["content"][:80],
            "Level": "INFO",
        })
    elif msg["role"] == "assistant" and msg.get("sql"):
        events.append({
            "Time": msg.get("ts", ""),
            "User": "system",
            "Event": "SQL executed",
            "Detail": msg["sql"][:80],
            "Level": "INFO",
        })

if not events:
    st.info("No activity in this session yet.")
else:
    df = pd.DataFrame(events)
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.download_button(
        "📥 Export audit log",
        data=df.to_csv(index=False),
        file_name=f"leafiq_audit_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
        mime="text/csv",
    )
