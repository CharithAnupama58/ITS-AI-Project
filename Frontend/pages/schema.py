"""
Frontend/pages/schema.py
Schema Visualiser — entity-relationship graph using streamlit-agraph.
"""
import streamlit as st
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar
from Frontend.services.api_client import schema_relationships, list_tables

st.set_page_config(page_title="Schema · LeafIQ", page_icon="🔗", layout="wide")
init_session()
require_auth()
render_sidebar("schema")

st.title("🔗 Schema Visualiser")
st.caption("Entity-relationship graph of the bought-leaf database.")

try:
    from streamlit_agraph import agraph, Node, Edge, Config

    @st.cache_data(ttl=600)
    def _rels():
        return schema_relationships()

    @st.cache_data(ttl=600)
    def _tables():
        return list_tables()

    rels = _rels()
    tables_meta = {t["table"]: t for t in _tables()}

    # Controls
    col1, col2 = st.columns([2, 1])
    search_filter = col1.text_input("Filter tables", "")
    max_nodes = col2.slider("Max tables", 10, 100, 30)

    # Build node + edge sets
    involved_tables = set()
    for r in rels:
        involved_tables.add(r["from_table"])
        involved_tables.add(r["to_table"])

    if search_filter:
        involved_tables = {t for t in involved_tables if search_filter.lower() in t.lower()}

    involved_tables = list(involved_tables)[:max_nodes]

    # Colour by domain group
    domain_colors = {
        "supplier": "#1a7c52", "greenleafsupply": "#1a7c52", "route": "#2d6a9f",
        "agent": "#2d6a9f", "isues": "#c0392b", "paymentaddition": "#c0392b",
        "processinfo": "#8e44ad", "processsettings": "#8e44ad",
        "factory": "#e67e22", "location": "#e67e22", "district": "#e67e22",
        "bank": "#16a085", "user": "#34495e", "company": "#34495e",
    }

    nodes = []
    for tbl in involved_tables:
        meta = tables_meta.get(tbl, {})
        rows = meta.get("approx_rows", 0) or 0
        color = domain_colors.get(tbl, "#95a5a6")
        size = max(15, min(40, 15 + rows // 5000))
        nodes.append(Node(
            id=tbl,
            label=tbl,
            size=size,
            color=color,
            title=f"{tbl}\n~{rows:,} rows · {meta.get('column_count',0)} cols",
        ))

    edges = []
    seen = set()
    for r in rels:
        if r["from_table"] in involved_tables and r["to_table"] in involved_tables:
            key = f"{r['from_table']}-{r['to_table']}"
            if key not in seen:
                edges.append(Edge(
                    source=r["from_table"],
                    target=r["to_table"],
                    label=f"{r['from_col']}→{r['to_col']}",
                ))
                seen.add(key)

    config = Config(
        width=900, height=600,
        directed=True,
        physics=True,
        hierarchical=False,
        nodeHighlightBehavior=True,
        highlightColor="#F7A7A6",
        collapsible=False,
    )

    st.caption(f"{len(nodes)} tables · {len(edges)} relationships")
    agraph(nodes=nodes, edges=edges, config=config)

except ImportError:
    st.warning("`streamlit-agraph` not installed. Install it with: `pip install streamlit-agraph`")
    st.info("Showing relationship table instead.")
    try:
        rels = schema_relationships()
        import pandas as pd
        if rels:
            st.dataframe(pd.DataFrame(rels), use_container_width=True, hide_index=True)
        else:
            st.info("No foreign key relationships found.")
    except Exception as e:
        st.error(f"Error: {e}")
except Exception as e:
    st.error(f"Could not load schema: {e}")
