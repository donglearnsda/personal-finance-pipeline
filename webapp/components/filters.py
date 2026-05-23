"""Reusable Streamlit filter widgets."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

BUCKETS = [
    "Fixed Cost",
    "Variable Cost",
    "Gift",
    "Traveling",
    "Sport Race",
    "Buffer",
    "Emergency Fund",
    "Saving",
]

ACCOUNTS = ["VCB", "TIMO"]


def date_range_filter(
    key_prefix: str = "date",
    default_days: int = 90,
) -> tuple[date, date]:
    """Render a start/end date picker and return (start, end)."""
    col1, col2 = st.columns(2)
    default_end = date.today()
    default_start = default_end - timedelta(days=default_days)

    start = col1.date_input("From", value=default_start, key=f"{key_prefix}_start")
    end = col2.date_input("To", value=default_end, key=f"{key_prefix}_end")
    return start, end  # type: ignore[return-value]


def bucket_multiselect(key: str = "buckets", default_all: bool = True) -> list[str]:
    """Render a multi-select for bucket categories."""
    default = BUCKETS if default_all else []
    return st.multiselect("Bucket", options=BUCKETS, default=default, key=key)


def account_multiselect(key: str = "accounts") -> list[str]:
    """Render a multi-select for bank accounts."""
    return st.multiselect("Account", options=ACCOUNTS, default=ACCOUNTS, key=key)


def apply_transaction_filters(
    df: pd.DataFrame,
    start: date,
    end: date,
    buckets: list[str],
    accounts: list[str],
) -> pd.DataFrame:
    """Filter a transactions DataFrame by date, bucket, and account."""
    mask = (
        (df["date"] >= pd.Timestamp(start))
        & (df["date"] <= pd.Timestamp(end))
        & (df["bucket"].isin(buckets))
        & (df["account"].isin(accounts))
    )
    return df[mask].copy()
