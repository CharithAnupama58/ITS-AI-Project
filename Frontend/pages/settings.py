"""
Frontend/pages/settings.py
Settings page — environment, model, database config, feature flags.
"""
import streamlit as st
import os
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar
from Frontend.services.api_client import health

st.set_page_config(page_title="Settings · LeafIQ", page_icon="⚙️", layout="wide")
init_session()
require_auth()
render_sidebar("settings")

# Only admin can see full settings
role = st.session_state.get("role", "analyst")

st.title("⚙️ Settings")

# ── Health status ─────────────────────────────────────────────────────────────
st.subheader("🔌 System Status")
try:
    h = health()
    db = h.get("db", {})
    c1, c2, c3 = st.columns(3)
    c1.metric("API", "🟢 Online")
    c2.metric("Database", "🟢 Connected" if db.get("connected") else "🔴 Disconnected")
    c3.metric("AI Model", h.get("model", "llama-3.1-8b-instant"))
except Exception as e:
    st.error(f"Could not reach API: {e}")

st.divider()

# ── Database config (admin only) ──────────────────────────────────────────────
st.subheader("🗄️ Database Configuration")
if role == "admin":
    st.info(f"""
    - **Host:** {os.getenv('DB_HOST', 'localhost')}:{os.getenv('DB_PORT', '3306')}
    - **Database:** {os.getenv('DB_NAME', 'bought_leaf_db')}
    - **User:** {os.getenv('DB_USER', 'root')}
    """)
else:
    st.info("Database: **bought_leaf_db** (MySQL)")

# ── AI model ──────────────────────────────────────────────────────────────────
st.subheader("🤖 AI Configuration")
st.info(f"""
- **Provider:** Groq (free tier)
- **Model:** `{os.getenv('GROQ_MODEL', 'llama-3.1-8b-instant')}`
- **Max tokens:** 1024 per agent call
""")

# ── Feature flags ─────────────────────────────────────────────────────────────
st.subheader("🚩 Feature Flags")
flags = {
    "Chat Assistant": True,
    "DB Explorer": True,
    "Schema Visualiser": True,
    "Analytics Dashboard": True,
    "Query History": True,
    "Agent Monitor": role == "admin",
    "Audit Logs": role == "admin",
}
for flag, enabled in flags.items():
    col1, col2 = st.columns([3, 1])
    col1.write(flag)
    col2.write("✅ Enabled" if enabled else "🔒 Admin only")

st.divider()

# ── User session ──────────────────────────────────────────────────────────────
st.subheader("👤 Session")
st.write(f"Username: **{st.session_state.get('username', '—')}**")
st.write(f"Role: **{role}**")
st.write(f"Chat messages: **{len(st.session_state.get('chat_history', []))}**")

if st.button("🗑️ Clear all session data", type="secondary"):
    for key in list(st.session_state.keys()):
        if key not in ["authenticated", "access_token", "username", "role"]:
            del st.session_state[key]
    st.success("Session cleared.")
    st.rerun()
