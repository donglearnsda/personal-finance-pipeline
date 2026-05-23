"""Page 1 — Dashboard: KPIs, budget vs actual, emergency fund trend."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from datetime import date

import pandas as pd
import streamlit as st

from src.utils.db import get_db
from webapp.components.charts import (
    budget_vs_actual_bar,
    emergency_fund_trend,
    saving_progress_gauge,
)

st.set_page_config(page_title="Dashboard", page_icon="📊", layout="wide")
st.title("📊 Dashboard")

db = st.session_state.get("db") or get_db()

_STATUS_EMOJI = {
    "upcoming":    "🔵",
    "on_track":    "🟢",
    "over_budget": "🔴",
    "under_spend": "🟡",
    "completed":   "✅",
}


@st.cache_data(ttl=300)
def load_kpis() -> dict:
    row = db.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN f.is_spending AND f.month = DATE_TRUNC('month', TODAY()) THEN f.abs_amount END), 0) AS mtd_spending,
            COUNT(CASE WHEN f.month = DATE_TRUNC('month', TODAY()) THEN 1 END)                                          AS mtd_count,
            COALESCE(SUM(CASE WHEN f.bucket = 'Emergency Fund' THEN f.abs_amount END), 0)                              AS ef_total,
            COALESCE(SUM(CASE WHEN f.bucket = 'Buffer' AND f.month = DATE_TRUNC('month', TODAY()) THEN f.abs_amount END), 0) AS buffer_spent,
            COALESCE(SUM(CASE WHEN f.bucket = 'Saving' THEN f.abs_amount END), 0)                                      AS saving_total,
            COALESCE(SUM(CASE WHEN f.is_spending THEN f.abs_amount END), 0)                                            AS total_spending_all
        FROM main_marts.fct_transactions f
        """
    ).fetchone()
    return {
        "mtd_spending":       row[0] or 0,
        "mtd_count":          row[1] or 0,
        "ef_total":           row[2] or 0,
        "buffer_spent":       row[3] or 0,
        "saving_total":       row[4] or 0,
        "total_spending_all": row[5] or 0,
    }


@st.cache_data(ttl=300)
def load_monthly_summary() -> pd.DataFrame:
    return db.fetch_df("SELECT * FROM main_marts.monthly_summary ORDER BY month DESC")


@st.cache_data(ttl=300)
def load_ef_tracker() -> pd.DataFrame:
    return db.fetch_df("SELECT * FROM main_marts.emergency_fund_tracker ORDER BY month")


@st.cache_data(ttl=300)
def load_planned_events() -> pd.DataFrame:
    return db.fetch_df("SELECT * FROM main_marts.planned_events_tracker ORDER BY planned_month")


# ─────────────────────────────────────────────────────────────────────────────
# KPI Row
# ─────────────────────────────────────────────────────────────────────────────
try:
    kpis = load_kpis()
    ef_pct          = kpis["ef_total"] / 50_000_000 * 100
    buffer_budget   = 2_500_000
    buffer_remaining = buffer_budget - kpis["buffer_spent"]
    buffer_pct      = buffer_remaining / buffer_budget * 100
    saving_pct      = kpis["saving_total"] / 200_000_000 * 100

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric(
        "🏦 Emergency Fund",
        f"{kpis['ef_total']/1e6:.2f}M VND",
        delta=f"{ef_pct:.1f}% of 50M target",
    )
    col2.metric(
        "🏠 Saving",
        f"{kpis['saving_total']/1e6:.2f}M VND",
        delta=f"{saving_pct:.1f}% of 200M target",
    )
    col3.metric(
        "🛡️ Buffer Remaining",
        f"{buffer_remaining/1e6:.2f}M VND",
        delta=f"{buffer_pct:.0f}% left this month",
        delta_color="normal" if buffer_pct >= 30 else "inverse",
    )
    col4.metric(
        "💸 MTD Spending",
        f"{kpis['mtd_spending']/1e6:.2f}M VND",
    )
    col5.metric(
        "📋 MTD Transactions",
        str(int(kpis["mtd_count"])),
    )
except Exception as exc:
    st.warning(f"Could not load KPIs — run `make dbt-run` first. ({exc})")
    kpis = {}

st.divider()

# ─────────────────────────────────────────────────────────────────────────────
# Budget vs Actual (recurring buckets) + Event spending side by side
# ─────────────────────────────────────────────────────────────────────────────
st.subheader("Budget vs Actual")

try:
    summary_df = load_monthly_summary()
    if not summary_df.empty:
        available_months = sorted(
            summary_df["month"].astype(str).str[:7].unique(), reverse=True
        )
        selected_month = st.selectbox("Select month", available_months, key="bva_month")

        st.plotly_chart(
            budget_vs_actual_bar(summary_df, selected_month),
            use_container_width=True,
        )
        st.caption("Event-based buckets (Gift / Traveling / Sport Event) are tracked separately below.")
    else:
        st.info("No summary data yet — run `make ingest && make dbt-run`.")
except Exception as exc:
    st.warning(f"Could not load monthly summary. ({exc})")

st.divider()

# ─────────────────────────────────────────────────────────────────────────────
# Emergency Fund + Saving gauges
# ─────────────────────────────────────────────────────────────────────────────
col_ef, col_saving = st.columns([2, 1])

with col_ef:
    st.subheader("Emergency Fund Trend")
    try:
        ef_df = load_ef_tracker()
        if not ef_df.empty:
            latest = ef_df.iloc[-1]
            st.caption(
                f"Accumulated: **{latest['accumulated_total']/1e6:.2f}M** | "
                f"Expected: **{latest['expected_total']/1e6:.2f}M** | "
                f"Variance: **{latest['variance']/1e6:+.2f}M**"
            )
        st.plotly_chart(emergency_fund_trend(ef_df), use_container_width=True)
    except Exception as exc:
        st.warning(f"Could not load EF tracker. ({exc})")

with col_saving:
    st.subheader("Saving Progress")
    try:
        saving_total = kpis.get("saving_total", 0)
        st.plotly_chart(saving_progress_gauge(saving_total), use_container_width=True)
        st.caption(f"Accumulated: **{saving_total/1e6:.2f}M VND** / 200M target")
    except Exception as exc:
        st.warning(f"Could not load saving gauge. ({exc})")

st.divider()

# ─────────────────────────────────────────────────────────────────────────────
# Planned Events — progress cards
# ─────────────────────────────────────────────────────────────────────────────
st.subheader("🗓️ Planned Events (Traveling / Sport Event / Gift)")

_STATUS_COLOR = {
    "upcoming":    ("🔵", "blue"),
    "in_progress": ("🟡", "orange"),
    "on_track":    ("🟢", "green"),
    "over_budget": ("🔴", "red"),
    "completed":   ("✅", "gray"),
}

_EVENT_BUCKETS = ["Traveling", "Sport Event", "Gift"]

with st.expander("➕ Add planned event"):
    with st.form("add_event_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        ev_name   = c1.text_input("Event name", placeholder="Đà Nẵng trip")
        ev_bucket = c2.selectbox("Bucket", _EVENT_BUCKETS)
        ev_month  = c3.date_input("Event month (first day)", value=date.today().replace(day=1))

        c4, c5 = st.columns(2)
        ev_target = c4.number_input("Target amount (VND)", min_value=0, step=100_000, value=1_000_000)
        ev_notes  = c5.text_input("Notes (optional)", placeholder="2 nights hotel + flights")

        st.caption(
            "Spending window is calculated automatically: from the day after the previous "
            "same-bucket event ends (or Jan 1 if this is the first). "
            "No need to set a start date."
        )

        submitted = st.form_submit_button("Add Event")
        if submitted and ev_name:
            try:
                db.execute(
                    """
                    INSERT INTO planned_events
                        (name, bucket, planned_month, target_amount, notes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [ev_name, ev_bucket, str(ev_month), float(ev_target), ev_notes or None],
                )
                st.success(f"Added: {ev_name}")
                st.cache_data.clear()
                st.rerun()
            except Exception as exc:
                st.error(f"Could not add event: {exc}")

try:
    events_df = load_planned_events()
    if events_df.empty:
        st.info("No planned events yet — use the form above to add one.")
    else:
        today = date.today()
        for _, ev in events_df.iterrows():
            actual       = float(ev["actual_amount"] or 0)
            target       = float(ev["target_amount"] or 1)
            pct          = actual / target
            remaining    = target - actual
            status       = str(ev.get("budget_status", "upcoming"))
            emoji, _     = _STATUS_COLOR.get(status, ("⚪", "gray"))
            planned_m    = str(ev["planned_month"])[:7]
            win_start    = str(ev.get("spending_start_date", ""))[:10]
            win_end      = str(ev.get("window_end", ""))[:10]

            # Days until event
            try:
                event_date = pd.to_datetime(ev["planned_month"]).date()
                days_left  = (event_date - today).days
                if days_left > 0:
                    timing = f"{days_left} days until event"
                elif days_left >= -30:
                    timing = "In progress"
                else:
                    timing = "Past"
            except Exception:
                timing = ""

            with st.container(border=True):
                col_info, col_nums = st.columns([3, 2])

                with col_info:
                    st.markdown(
                        f"**{emoji} {ev['event_name']}** &nbsp;·&nbsp; "
                        f"`{ev['bucket']}` &nbsp;·&nbsp; {planned_m}"
                    )
                    if win_start and win_start != planned_m:
                        st.caption(f"Spending window: {win_start} → {win_end}  ·  {timing}")
                    else:
                        st.caption(timing)

                    bar_color = "red" if pct >= 1.0 else ("orange" if pct >= 0.7 else "green")
                    st.progress(min(pct, 1.0))

                with col_nums:
                    st.metric(
                        "Spent / Target",
                        f"{actual/1e6:.2f}M / {target/1e6:.2f}M VND",
                        delta=f"Remaining: {remaining/1e6:.2f}M" if remaining > 0 else "OVER BUDGET",
                        delta_color="normal" if remaining > 0 else "inverse",
                    )
                    st.caption(f"{pct*100:.0f}% used  ·  {status.replace('_', ' ').title()}")

                if ev.get("notes"):
                    st.caption(f"Notes: {ev['notes']}")

except Exception as exc:
    st.warning(f"Could not load planned events. ({exc})")
