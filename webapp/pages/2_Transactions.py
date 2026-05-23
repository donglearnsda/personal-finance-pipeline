"""Page 2 — Transactions: interactive table with filters and CSV export."""

from __future__ import annotations

import io
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd
import streamlit as st

from src.utils.db import get_db
from webapp.components.filters import (
    account_multiselect,
    apply_transaction_filters,
    bucket_multiselect,
    date_range_filter,
)

st.set_page_config(page_title="Transactions", page_icon="📋", layout="wide")
st.title("📋 Transactions")

db = st.session_state.get("db") or get_db()


@st.cache_data(ttl=300)
def load_transactions() -> pd.DataFrame:
    return db.fetch_df(
        """
        SELECT
            transaction_id,
            date,
            account,
            bucket,
            signed_amount,
            abs_amount,
            confidence,
            needs_review,
            description,
            month
        FROM main_marts.fct_transactions
        ORDER BY date DESC
        """
    )


# ── Sidebar Filters ───────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Filters")
    start, end = date_range_filter(default_days=90)
    buckets = bucket_multiselect()
    accounts = account_multiselect()

    show_needs_review = st.checkbox("Show only 'Needs Review'", value=False)

# ── Load & Filter ─────────────────────────────────────────────────────────────
try:
    df = load_transactions()
    df["date"] = pd.to_datetime(df["date"])

    filtered = apply_transaction_filters(df, start, end, buckets, accounts)

    if show_needs_review:
        filtered = filtered[filtered["needs_review"] == True]

except Exception as exc:
    st.warning(f"Could not load transactions — run `make dbt-run` first. ({exc})")
    st.stop()

# ── Summary Metrics ───────────────────────────────────────────────────────────
col1, col2, col3 = st.columns(3)
col1.metric("Total Transactions", len(filtered))
col2.metric("Total Spending", f"{filtered[filtered['signed_amount']<0]['abs_amount'].sum()/1e6:.2f}M VND")
col3.metric("Needs Review", int(filtered["needs_review"].sum()))

st.divider()

# ── Interactive Table ─────────────────────────────────────────────────────────
display_df = filtered[[
    "date", "account", "bucket", "signed_amount", "confidence", "needs_review", "description"
]].copy()
display_df["date"] = display_df["date"].dt.strftime("%Y-%m-%d")
display_df["signed_amount"] = display_df["signed_amount"].apply(
    lambda v: f"{v:,.0f} ₫"
)
display_df["confidence"] = display_df["confidence"].apply(
    lambda v: f"{v:.0%}" if pd.notna(v) else "—"
)
display_df.columns = ["Date", "Account", "Bucket", "Amount", "Confidence", "Review?", "Description"]

st.dataframe(
    display_df,
    use_container_width=True,
    height=500,
    column_config={
        "Review?": st.column_config.CheckboxColumn("Review?"),
    },
)

# ── Export ────────────────────────────────────────────────────────────────────
csv_buffer = io.StringIO()
filtered.to_csv(csv_buffer, index=False)
st.download_button(
    label="⬇️ Export filtered transactions as CSV",
    data=csv_buffer.getvalue(),
    file_name=f"transactions_{start}_{end}.csv",
    mime="text/csv",
)

# ── Spending by Bucket (mini table) ──────────────────────────────────────────
st.divider()
st.subheader("Spending by Bucket (filtered period)")
bucket_summary = (
    filtered[filtered["signed_amount"] < 0]
    .groupby("bucket")["abs_amount"]
    .agg(["sum", "count", "mean"])
    .rename(columns={"sum": "Total (VND)", "count": "# Txns", "mean": "Avg (VND)"})
    .sort_values("Total (VND)", ascending=False)
)
bucket_summary["Total (VND)"] = bucket_summary["Total (VND)"].apply(lambda v: f"{v:,.0f}")
bucket_summary["Avg (VND)"] = bucket_summary["Avg (VND)"].apply(lambda v: f"{v:,.0f}")
st.dataframe(bucket_summary, use_container_width=True)
