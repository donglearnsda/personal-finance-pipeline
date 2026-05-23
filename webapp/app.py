"""Streamlit entry point — shared DB connection and global config."""

import os
import sys
from pathlib import Path

# Ensure project root is on sys.path so `src` is importable
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(
    page_title="Personal Finance Dashboard",
    page_icon="💰",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Inject shared DB manager into session state so pages can reuse it
if "db" not in st.session_state:
    from src.utils.db import DBManager
    db = DBManager()
    db.init_schema()
    st.session_state["db"] = db

st.title("💰 Personal Finance Dashboard")
st.markdown(
    """
    Welcome! Use the sidebar to navigate between pages.

    | Page | Description |
    |------|-------------|
    | 📊 Dashboard | KPIs, budget vs actual, emergency fund trend |
    | 📋 Transactions | Interactive transaction explorer with filters |
    | 📈 Analysis | Spending trends, alerts, overspending breakdown |
    """
)

st.info(
    "Run `make ingest` to pull the latest bank emails, "
    "then `make dbt-run` to refresh the aggregated models.",
    icon="ℹ️",
)
