"""
Frontend/components/common.py
Reusable Streamlit UI components.
"""
from __future__ import annotations

import streamlit as st
import pandas as pd


def render_sidebar(active_page: str):
    """
    Left navigation sidebar with status indicators.
    active_page: the current page key (e.g. 'chat')
    """
    with st.sidebar:
        st.markdown("### 🍃 LeafIQ Enterprise")
        st.caption(f"Logged in as **{st.session_state.get('username','?')}** · {st.session_state.get('role','').title()}")
        st.divider()

        pages = {
            "chat":      ("💬", "Chat Assistant"),
            "db":        ("🗄️", "DB Explorer"),
            "schema":    ("🔗", "Schema Visualiser"),
            "analytics": ("📊", "Analytics"),
            "history":   ("🕑", "Query History"),
            "agents":    ("🤖", "Agent Monitor"),
            "audit":     ("🛡️", "Audit Logs"),
            "settings":  ("⚙️", "Settings"),
        }

        for key, (icon, label) in pages.items():
            selected = active_page == key
            if st.sidebar.button(
                f"{icon} {label}",
                key=f"nav_{key}",
                use_container_width=True,
                type="primary" if selected else "secondary",
            ):
                st.switch_page(f"pages/{key}.py")

        st.divider()

        # Status indicators
        from Frontend.services.api_client import health
        h = health()
        db_ok = h.get("db", {}).get("connected", False)
        st.caption(f"{'🟢' if db_ok else '🔴'} Database")
        st.caption(f"🟢 API")
        st.caption(f"🤖 {h.get('model','llama-3.1-8b-instant')}")

        if st.button("🚪 Logout", use_container_width=True):
            for key in ["authenticated", "access_token", "username", "role"]:
                st.session_state[key] = "" if key != "authenticated" else False
            st.rerun()


def metric_card(label: str, value: str, delta: str = "", delta_color: str = "normal"):
    """Single KPI card using st.metric."""
    st.metric(label=label, value=value, delta=delta, delta_color=delta_color)


def sql_block(sql: str, label: str = "Generated SQL"):
    """Expandable SQL display."""
    with st.expander(label, expanded=False):
        st.code(sql, language="sql")


def data_table(rows: list, label: str = "", max_rows: int = 200):
    """Display query results as a styled dataframe."""
    if not rows:
        st.info("No rows returned.")
        return
    df = pd.DataFrame(rows[:max_rows])
    if label:
        st.caption(label)
    st.dataframe(df, use_container_width=True, hide_index=True)


def agent_trace(state: dict):
    """Visual workflow trace for the Agent Monitor page."""
    if not state:
        return
    latency = state.get("latency_ms", {})
    stages = [
        ("intent",    "🎯 Intent Agent",    state.get("intent", {})),
        ("schema",    "📐 Schema Agent",    state.get("schema_info", {})),
        ("sql",       "🧩 SQL Agent",       state.get("sql_result", {})),
        ("validator", "✅ Validator",       state.get("validation", {})),
        ("execution", "⚡ Execution",       {"rows": len(state.get("db_rows", []))}),
        ("response",  "💬 Response Agent",  {"answer_len": len(state.get("final_answer", ""))}),
    ]
    cols = st.columns(len(stages))
    for col, (key, label, detail) in zip(cols, stages):
        ms = latency.get(key, 0)
        col.metric(label, f"{ms} ms")
    st.divider()
    for key, label, detail in stages:
        with st.expander(f"{label} output"):
            st.json(detail)


def login_form() -> bool:
    """Render login form. Returns True on successful login."""
    from Frontend.services.api_client import login

    st.title("🍃 LeafIQ Enterprise")
    st.subheader("Sign in to continue")

    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign In", use_container_width=True)

    if submitted:
        try:
            resp = login(username, password)
            st.session_state.authenticated = True
            st.session_state.access_token = resp["access_token"]
            st.session_state.username = username
            st.session_state.role = resp.get("role", "analyst")
            st.rerun()
        except Exception:
            st.error("Invalid credentials. Try admin/admin123 or analyst/analyst123.")

    return st.session_state.get("authenticated", False)


def require_auth():
    """Guard: redirect to login if not authenticated."""
    from Frontend.state.session import init_session
    init_session()
    if not st.session_state.get("authenticated"):
        login_form()
        st.stop()
