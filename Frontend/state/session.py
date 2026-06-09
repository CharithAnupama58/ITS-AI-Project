"""
Frontend/state/session.py
Centralised st.session_state initialisation and accessors.
All keys defined here — never scatter session_state assignments across pages.
"""
from __future__ import annotations

import streamlit as st
from datetime import datetime


def init_session():
    """Call once at the top of app.py before any page renders."""
    defaults = {
        # Auth
        "authenticated": False,
        "username": "",
        "role": "",
        "access_token": "",

        # Chat
        "chat_history": [],          # list of {role, content, sql, rows, latency, ts}
        "current_session_id": "",
        "suggested_questions": [
            "Which suppliers delivered the highest leaf volume this month?",
            "Show leaf collection trends by route for the past 3 months",
            "What is the total net weight received per leaf type today?",
            "List all active agents and their assigned routes",
            "Which suppliers have outstanding deductions (isues) above LKR 10,000?",
            "Show the top 10 suppliers by average kg per delivery",
        ],

        # DB Explorer
        "selected_table": None,
        "table_search": "",

        # Analytics
        "analytics_period": "3M",

        # Agent monitor (last run trace)
        "last_workflow_state": None,

        # Preferences
        "theme": "light",
        "sidebar_collapsed": False,

        # Notifications
        "notifications": [],
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def add_chat_message(role: str, content: str, **meta):
    st.session_state.chat_history.append({
        "role": role,
        "content": content,
        "ts": datetime.now().strftime("%H:%M"),
        **meta,
    })


def clear_chat():
    st.session_state.chat_history = []
    st.session_state.current_session_id = ""


def push_notification(msg: str, level: str = "info"):
    st.session_state.notifications.append({"msg": msg, "level": level})


def pop_notifications() -> list:
    n = st.session_state.notifications.copy()
    st.session_state.notifications = []
    return n
