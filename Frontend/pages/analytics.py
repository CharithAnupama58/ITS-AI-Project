"""
Frontend/pages/analytics.py
Analytics Dashboard — KPIs, leaf supply trends, route performance, top suppliers.
"""
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
from Frontend.state.session import init_session
from Frontend.components.common import require_auth, render_sidebar
from Frontend.services.api_client import get_kpis, get_leaf_supply_summary, get_top_suppliers, get_route_performance

st.set_page_config(page_title="Analytics · LeafIQ", page_icon="📊", layout="wide")
init_session()
require_auth()
render_sidebar("analytics")

st.title("📊 Analytics Dashboard")
st.caption("Business metrics for the bought-leaf operation.")

# ── KPIs ──────────────────────────────────────────────────────────────────────
try:
    kpis = get_kpis()
except Exception:
    kpis = {}

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Active Suppliers", f"{kpis.get('total_suppliers', '—'):,}" if kpis.get('total_suppliers') else "—")
this_kg = kpis.get("this_month_kg", 0) or 0
last_kg = kpis.get("last_month_kg", 1) or 1
delta_pct = round(((this_kg - last_kg) / last_kg) * 100, 1) if last_kg else 0
k2.metric("Leaf This Month (kg)", f"{this_kg:,.0f}", delta=f"{delta_pct:+.1f}%")
k3.metric("Leaf Last Month (kg)", f"{last_kg:,.0f}")
k4.metric("Active Routes", f"{kpis.get('active_routes', '—')}")
k5.metric("Active Agents", f"{kpis.get('active_agents', '—')}")

st.divider()

# ── Leaf supply trend ─────────────────────────────────────────────────────────
col1, col2 = st.columns(2)

with col1:
    st.subheader("📈 Monthly Leaf Supply Trend")
    try:
        supply_data = get_leaf_supply_summary()
        if supply_data:
            df = pd.DataFrame(supply_data)
            df["total_kg"] = pd.to_numeric(df["total_kg"], errors="coerce")
            fig = px.bar(
                df, x="month", y="total_kg",
                labels={"month": "Month", "total_kg": "Net Weight (kg)"},
                color_discrete_sequence=["#1a7c52"],
            )
            fig.update_layout(margin=dict(l=0, r=0, t=20, b=0), height=280)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No supply data available.")
    except Exception as e:
        st.warning(f"Could not load supply trend: {e}")

with col2:
    st.subheader("🛣️ Route Performance (last 30 days)")
    try:
        route_data = get_route_performance()
        if route_data:
            df = pd.DataFrame(route_data)
            df["total_kg"] = pd.to_numeric(df["total_kg"], errors="coerce")
            fig = px.bar(
                df.head(10), x="total_kg", y="route", orientation="h",
                labels={"total_kg": "Net Weight (kg)", "route": "Route"},
                color_discrete_sequence=["#2d6a9f"],
            )
            fig.update_layout(margin=dict(l=0, r=0, t=20, b=0), height=280, yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No route data available.")
    except Exception as e:
        st.warning(f"Could not load route performance: {e}")

# ── Top suppliers ─────────────────────────────────────────────────────────────
st.divider()
st.subheader("🏆 Top Suppliers (last 90 days)")
limit = st.slider("Show top N suppliers", 5, 50, 10)

try:
    supplier_data = get_top_suppliers(limit=limit)
    if supplier_data:
        df = pd.DataFrame(supplier_data)
        df["total_kg"] = pd.to_numeric(df["total_kg"], errors="coerce")
        df["avg_kg_per_delivery"] = pd.to_numeric(df["avg_kg_per_delivery"], errors="coerce").round(1)

        c1, c2 = st.columns(2)
        with c1:
            fig = px.bar(
                df, x="supplier_name", y="total_kg",
                color="route",
                labels={"supplier_name": "Supplier", "total_kg": "Total kg"},
                title="Total kg by supplier",
            )
            fig.update_xaxes(tickangle=45)
            fig.update_layout(margin=dict(l=0, r=0, t=40, b=80), height=350, showlegend=False)
            st.plotly_chart(fig, use_container_width=True)

        with c2:
            fig2 = px.scatter(
                df, x="delivery_count", y="avg_kg_per_delivery",
                size="total_kg", color="route",
                hover_name="supplier_name",
                labels={"delivery_count": "Deliveries", "avg_kg_per_delivery": "Avg kg/delivery"},
                title="Consistency vs volume",
            )
            fig2.update_layout(margin=dict(l=0, r=0, t=40, b=0), height=350, showlegend=False)
            st.plotly_chart(fig2, use_container_width=True)

        # Datatable below charts
        st.dataframe(
            df[["supplier_name", "route", "total_kg", "delivery_count", "avg_kg_per_delivery"]],
            use_container_width=True, hide_index=True,
        )
    else:
        st.info("No supplier data available.")
except Exception as e:
    st.warning(f"Could not load supplier data: {e}")

# ── Ask follow-up ─────────────────────────────────────────────────────────────
st.divider()
if st.button("💬 Drill deeper with AI Chat", use_container_width=False):
    st.switch_page("pages/chat.py")
