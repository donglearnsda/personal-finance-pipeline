"""Page 3 — Analysis: spending trends, alerts, overspending breakdown."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd
import streamlit as st

from src.alerts.rules import AlertEngine
from src.utils.db import get_db
from webapp.components.charts import spending_daily_bar, spending_monthly_bar

st.set_page_config(page_title="Analysis", page_icon="📈", layout="wide")
st.title("📈 Analysis")

db = st.session_state.get("db") or get_db()

_SEVERITY_EMOJI = {"red": "🔴", "yellow": "🟡", "green": "🟢"}


@st.cache_data(ttl=300)
def load_fct() -> pd.DataFrame:
    return db.fetch_df(
        """
        SELECT * FROM main_marts.fct_transactions ORDER BY date DESC
        """
    )


@st.cache_data(ttl=300)
def load_monthly_summary() -> pd.DataFrame:
    return db.fetch_df("SELECT * FROM main_marts.monthly_summary ORDER BY month DESC")


# ── Live Alert Panel ──────────────────────────────────────────────────────────
st.subheader("🚨 Financial Health Alerts")

try:
    engine = AlertEngine(db)
    alerts = engine.run_all_checks()
    if alerts:
        rows = []
        for a in alerts:
            rows.append({
                "Status": _SEVERITY_EMOJI.get(a.severity, "⚪"),
                "Rule": a.rule.replace("_", " ").title(),
                "Message": a.message,
            })
        alert_df = pd.DataFrame(rows)
        st.dataframe(alert_df, use_container_width=True, hide_index=True)
    else:
        st.success("All clear — no active alerts!")
except Exception as exc:
    st.warning(f"Could not evaluate alerts. ({exc})")

st.divider()

# ── Spending Trend ────────────────────────────────────────────────────────────
st.subheader("Spending by Bucket")

try:
    fct_df = load_fct()
    fct_df["date"] = pd.to_datetime(fct_df["date"])

    view_mode = st.radio("View by", ["Daily", "Monthly"], horizontal=True, key="spend_view")

    if view_mode == "Daily":
        spending_only = fct_df[fct_df["is_spending"]]
        if not spending_only.empty:
            min_date = spending_only["date"].min().date()
            max_date = spending_only["date"].max().date()
        else:
            from datetime import date as _date
            min_date = max_date = _date.today()

        col_s, col_e = st.columns(2)
        start_date = col_s.date_input("From", value=min_date, min_value=min_date, max_value=max_date, key="daily_start")
        end_date   = col_e.date_input("To",   value=max_date, min_value=min_date, max_value=max_date, key="daily_end")

        st.plotly_chart(
            spending_daily_bar(fct_df, str(start_date), str(end_date)),
            use_container_width=True,
        )
    else:
        st.plotly_chart(spending_monthly_bar(fct_df), use_container_width=True)

except Exception as exc:
    st.warning(f"Could not load spending trend. ({exc})")

st.divider()

# ── Overspending Breakdown ────────────────────────────────────────────────────
st.subheader("Overspending Breakdown")
try:
    summary_df = load_monthly_summary()
    over_df = summary_df[summary_df["status"].isin(["over", "warning"])].copy()

    if over_df.empty:
        st.success("No overspending detected in any month!")
    else:
        over_df["month"] = over_df["month"].astype(str).str[:7]
        over_df["Overspend (VND)"] = (over_df["actual_amount"] - over_df["budget_amount"]).apply(
            lambda v: f"+{v:,.0f}" if v > 0 else f"{v:,.0f}"
        )
        over_df["Budget (M)"] = (over_df["budget_amount"] / 1e6).round(2)
        over_df["Actual (M)"] = (over_df["actual_amount"] / 1e6).round(2)
        over_df["% Used"] = over_df["pct_used"].apply(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
        over_df["Status"] = over_df["status"].map({"over": "🔴 Over", "warning": "🟡 Warning"})

        st.dataframe(
            over_df[["month", "bucket", "Budget (M)", "Actual (M)", "Overspend (VND)", "% Used", "Status"]],
            use_container_width=True,
            hide_index=True,
        )
except Exception as exc:
    st.warning(f"Could not load overspending data. ({exc})")

st.divider()

# ── Month-over-Month Change ───────────────────────────────────────────────────
st.subheader("Month-over-Month Spending Change")
try:
    fct_df = load_fct()
    fct_df["date"] = pd.to_datetime(fct_df["date"])
    spending = fct_df[fct_df["signed_amount"] < 0].copy()
    spending["month"] = spending["date"].dt.to_period("M").astype(str)

    mom = (
        spending.groupby("month")["abs_amount"]
        .sum()
        .reset_index()
        .rename(columns={"abs_amount": "total"})
        .sort_values("month")
    )
    mom["prev_month"] = mom["total"].shift(1)
    mom["mom_change_pct"] = ((mom["total"] - mom["prev_month"]) / mom["prev_month"] * 100).round(1)
    mom["total_M"] = (mom["total"] / 1e6).round(2)
    mom["change"] = mom["mom_change_pct"].apply(
        lambda v: f"+{v:.1f}%" if pd.notna(v) and v > 0 else (f"{v:.1f}%" if pd.notna(v) else "—")
    )

    st.dataframe(
        mom[["month", "total_M", "change"]].rename(
            columns={"month": "Month", "total_M": "Total Spending (M VND)", "change": "MoM Change"}
        ),
        use_container_width=True,
        hide_index=True,
    )
except Exception as exc:
    st.warning(f"Could not compute MoM data. ({exc})")
