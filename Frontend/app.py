"""
Frontend/app.py
Entry point for the LeafIQ Enterprise Streamlit application.
Run with:  streamlit run Frontend/app.py
"""
import streamlit as st
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar

st.set_page_config(
    page_title="LeafIQ Enterprise",
    page_icon="🍃",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_session()
require_auth()

# Redirect to chat (home page) once authenticated
st.switch_page("pages/chat.py")
