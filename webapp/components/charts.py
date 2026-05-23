"""Plotly chart builders for the Streamlit dashboard."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

_BUCKET_COLORS = {
    "Fixed Cost":     "#636EFA",
    "Variable Cost":  "#EF553B",
    "Gift":           "#00CC96",
    "Traveling":      "#AB63FA",
    "Sport Event":    "#FFA15A",
    "Buffer":         "#19D3F3",
    "Emergency Fund": "#FF6692",
    "Saving":         "#B6E880",
}

# Buckets that have a recurring monthly budget target
_RECURRING_BUCKETS = {"Fixed Cost", "Variable Cost", "Buffer", "Emergency Fund", "Saving"}
# Buckets that are event-driven (target lives in planned_events)
_EVENT_BUCKETS = {"Gift", "Traveling", "Sport Event"}


def budget_vs_actual_bar(monthly_summary: pd.DataFrame, month: str) -> go.Figure:
    """Grouped bar chart: budget vs actual for recurring buckets only."""
    df = monthly_summary[
        monthly_summary["month"].astype(str).str.startswith(str(month)[:7])
        & monthly_summary["bucket"].isin(_RECURRING_BUCKETS)
    ].copy()
    if df.empty:
        return go.Figure().update_layout(title="No recurring budget data for selected month")

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Budget",
        x=df["bucket"],
        y=df["budget_amount"] / 1_000_000,
        marker_color="rgba(100,100,200,0.35)",
        text=df["budget_amount"].apply(lambda v: f"{v/1e6:.1f}M"),
        textposition="outside",
    ))
    fig.add_trace(go.Bar(
        name="Actual",
        x=df["bucket"],
        y=df["actual_amount"] / 1_000_000,
        marker_color=[
            "#e74c3c" if row["status"] in ("over", "warning") else "#2ecc71"
            for _, row in df.iterrows()
        ],
        text=df["actual_amount"].apply(lambda v: f"{v/1e6:.1f}M"),
        textposition="outside",
    ))
    fig.update_layout(
        barmode="group",
        title=f"Budget vs Actual (Recurring) — {str(month)[:7]}",
        yaxis_title="Million VND",
        xaxis_title="",
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
        height=400,
    )
    return fig


def event_buckets_progress(monthly_summary: pd.DataFrame, month: str) -> go.Figure:
    """Horizontal bar chart showing event-bucket actual vs monthly total for the month."""
    df = monthly_summary[
        monthly_summary["month"].astype(str).str.startswith(str(month)[:7])
        & monthly_summary["bucket"].isin(_EVENT_BUCKETS)
    ].copy()
    if df.empty:
        return go.Figure().update_layout(title="No event spending this month")

    df = df.sort_values("actual_amount", ascending=True)
    colors = [_BUCKET_COLORS.get(b, "#aaa") for b in df["bucket"]]

    fig = go.Figure(go.Bar(
        x=df["actual_amount"] / 1_000_000,
        y=df["bucket"],
        orientation="h",
        marker_color=colors,
        text=df["actual_amount"].apply(lambda v: f"{v/1e6:.2f}M"),
        textposition="outside",
    ))
    fig.update_layout(
        title=f"Event Spending — {str(month)[:7]}",
        xaxis_title="Million VND",
        yaxis_title="",
        height=220,
    )
    return fig


def emergency_fund_trend(ef_tracker: pd.DataFrame) -> go.Figure:
    """Line chart showing accumulated EF vs expected trajectory."""
    if ef_tracker.empty:
        return go.Figure().update_layout(title="No Emergency Fund data yet")

    ef_tracker = ef_tracker.copy()
    ef_tracker["month_str"] = ef_tracker["month"].astype(str).str[:7]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=ef_tracker["month_str"],
        y=ef_tracker["accumulated_total"] / 1_000_000,
        name="Accumulated",
        mode="lines+markers",
        line=dict(color="#FF6692", width=2),
        marker=dict(size=8),
        text=ef_tracker["accumulated_total"].apply(lambda v: f"{v/1e6:.2f}M"),
        hovertemplate="%{x}<br>%{text}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=ef_tracker["month_str"],
        y=ef_tracker["expected_total"] / 1_000_000,
        name="Expected (2.5M/month)",
        mode="lines",
        line=dict(color="#636EFA", dash="dash", width=1.5),
    ))
    fig.add_hline(
        y=50.0,
        line_dash="dot",
        line_color="green",
        annotation_text="Target 50M",
    )
    fig.update_layout(
        title="Emergency Fund Progress",
        yaxis_title="Million VND",
        xaxis=dict(type="category", title="Month"),
        height=360,
    )
    return fig


def spending_daily_bar(fct: pd.DataFrame, start_date: str | None = None, end_date: str | None = None) -> go.Figure:
    """Stacked bar chart of daily spending by bucket with optional date filter."""
    spending = fct[fct["is_spending"]].copy()
    if spending.empty:
        return go.Figure().update_layout(title="No spending data")

    spending["date_str"] = pd.to_datetime(spending["date"]).dt.strftime("%Y-%m-%d")

    if start_date:
        spending = spending[spending["date_str"] >= str(start_date)]
    if end_date:
        spending = spending[spending["date_str"] <= str(end_date)]

    if spending.empty:
        return go.Figure().update_layout(title="No spending data in selected range")

    pivot = (
        spending.groupby(["date_str", "bucket"])["abs_amount"]
        .sum()
        .reset_index()
        .pivot(index="date_str", columns="bucket", values="abs_amount")
        .fillna(0)
        .sort_index()
    )

    fig = go.Figure()
    for bucket in pivot.columns:
        fig.add_trace(go.Bar(
            x=pivot.index,
            y=pivot[bucket] / 1_000_000,
            name=bucket,
            marker_color=_BUCKET_COLORS.get(bucket, "#aaa"),
            hovertemplate=f"<b>{bucket}</b><br>%{{x}}<br>%{{y:.3f}}M VND<extra></extra>",
        ))

    fig.update_layout(
        barmode="stack",
        title="Daily Spending by Bucket",
        yaxis_title="Million VND",
        xaxis=dict(type="category", title="Date", tickangle=-45),
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
        height=420,
    )
    return fig


def spending_monthly_bar(fct: pd.DataFrame) -> go.Figure:
    """Stacked bar chart of monthly spending by bucket."""
    spending = fct[fct["is_spending"]].copy()
    if spending.empty:
        return go.Figure().update_layout(title="No spending data")

    spending["month_str"] = pd.to_datetime(spending["date"]).dt.strftime("%Y-%m")
    pivot = (
        spending.groupby(["month_str", "bucket"])["abs_amount"]
        .sum()
        .reset_index()
        .pivot(index="month_str", columns="bucket", values="abs_amount")
        .fillna(0)
        .sort_index()
    )

    fig = go.Figure()
    for bucket in pivot.columns:
        fig.add_trace(go.Bar(
            x=pivot.index,
            y=pivot[bucket] / 1_000_000,
            name=bucket,
            marker_color=_BUCKET_COLORS.get(bucket, "#aaa"),
            hovertemplate=f"<b>{bucket}</b><br>%{{x}}<br>%{{y:.2f}}M VND<extra></extra>",
        ))

    fig.update_layout(
        barmode="stack",
        title="Monthly Spending by Bucket",
        yaxis_title="Million VND",
        xaxis=dict(type="category", title="Month"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
        height=400,
    )
    return fig


def saving_progress_gauge(accumulated_saving: float, target: float = 200_000_000) -> go.Figure:
    """Gauge chart for saving progress toward house purchase target."""
    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta",
        value=accumulated_saving / 1_000_000,
        number={"suffix": "M VND"},
        delta={"reference": target / 1_000_000, "relative": True},
        gauge={
            "axis": {"range": [0, target / 1_000_000]},
            "bar": {"color": "#2ecc71"},
            "steps": [
                {"range": [0, target * 0.5 / 1_000_000], "color": "#fadbd8"},
                {"range": [target * 0.5 / 1_000_000, target * 0.9 / 1_000_000], "color": "#fdebd0"},
            ],
            "threshold": {
                "line": {"color": "green", "width": 4},
                "thickness": 0.75,
                "value": target / 1_000_000,
            },
        },
        title={"text": "Saving Progress (Target: 200M)"},
    ))
    fig.update_layout(height=280)
    return fig
