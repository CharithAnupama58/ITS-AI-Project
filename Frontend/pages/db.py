"""
Frontend/pages/db.py
Database Explorer — browse tables, columns, row counts, FK relationships.
"""
import streamlit as st
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar
from Frontend.services.api_client import list_tables, table_detail
import pandas as pd

st.set_page_config(page_title="DB Explorer · LeafIQ", page_icon="🗄️", layout="wide")
init_session()
require_auth()
render_sidebar("db")

st.title("🗄️ Database Explorer")
st.caption("Browse the bought-leaf MySQL schema — tables, columns, keys.")

# ── Load table list ───────────────────────────────────────────────────────────
@st.cache_data(ttl=300)
def _tables():
    return list_tables()

try:
    tables = _tables()
except Exception as e:
    st.error(f"Cannot reach API: {e}")
    st.stop()

# ── Search + filter ───────────────────────────────────────────────────────────
col1, col2 = st.columns([2, 1])
search = col1.text_input("🔍 Search tables", placeholder="supplier, route, leaf…")
sort_by = col2.selectbox("Sort by", ["rows (desc)", "name (asc)", "size (desc)"])

filtered = [t for t in tables if search.lower() in t["table"].lower()] if search else tables

if sort_by == "name (asc)":
    filtered = sorted(filtered, key=lambda x: x["table"])
elif sort_by == "size (desc)":
    filtered = sorted(filtered, key=lambda x: -(x.get("size_kb") or 0))
else:
    filtered = sorted(filtered, key=lambda x: -(x.get("approx_rows") or 0))

# ── Summary metrics ───────────────────────────────────────────────────────────
c1, c2, c3 = st.columns(3)
c1.metric("Total tables", len(tables))
total_rows = sum((t.get("approx_rows") or 0) for t in tables)
c2.metric("Approx total rows", f"{total_rows:,}")
c3.metric("Showing", len(filtered))

st.divider()

# ── Two-column layout: table list + detail ────────────────────────────────────
left, right = st.columns([1, 2])

with left:
    st.subheader("Tables")
    for t in filtered:
        label = f"**{t['table']}** · {(t.get('approx_rows') or 0):,} rows"
        if st.button(label, key=f"tbl_{t['table']}", use_container_width=True):
            st.session_state.selected_table = t["table"]

with right:
    selected = st.session_state.get("selected_table")
    if not selected:
        st.info("← Select a table to see its schema.")
    else:
        st.subheader(f"📋 `{selected}`")
        try:
            detail = table_detail(selected)
            cols = detail.get("columns", [])
            df = pd.DataFrame(cols)
            # Pretty up the key column
            df["key"] = df["key"].map(lambda k: "🔑 PK" if k == "PRI" else ("🔗 FK" if k == "MUL" else ""))
            df["nullable"] = df["nullable"].map(lambda n: "✅" if n else "❌")
            st.dataframe(
                df.rename(columns={"column": "Column", "type": "Type",
                                   "key": "Key", "nullable": "Nullable", "comment": "Comment"}),
                use_container_width=True,
                hide_index=True,
            )
            st.caption(f"{len(cols)} columns")

            # Quick query button
            if st.button(f"💬 Ask about `{selected}`", use_container_width=True):
                st.session_state["_pending_question"] = f"Show me a summary of the {selected} table"
                st.switch_page("pages/chat.py")

        except Exception as e:
            st.error(f"Error loading table detail: {e}")
