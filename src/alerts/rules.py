"""Alert rule engine for financial health checks."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from src.utils.db import DBManager, get_db

logger = logging.getLogger(__name__)

AlertSeverity = Literal["red", "yellow", "green"]

# Budget targets (VND)
_EMERGENCY_FUND_TARGET = Decimal("50_000_000")  # 50M by mid-2027
_EMERGENCY_FUND_MONTHLY = Decimal("2_500_000")  # 2.5M/month contribution
_HOUSE_SAVING_TARGET = Decimal("200_000_000")   # 200M accumulated saving
_BUFFER_MONTHLY = Decimal("2_500_000")
_BUFFER_MIN_RATIO = Decimal("0.30")             # alert if < 30% remaining
_OVERSPEND_THRESHOLD = Decimal("1.20")          # alert if > 120% of budget


@dataclass
class Alert:
    rule: str
    severity: AlertSeverity
    message: str
    detail: dict = field(default_factory=dict)


class AlertEngine:
    """Evaluates all financial alert rules against current DuckDB data."""

    def __init__(self, db: DBManager | None = None) -> None:
        self._db = db or get_db()

    def run_all_checks(self, reference_month: date | None = None) -> list[Alert]:
        """Run every rule and return a list of Alerts (all severities)."""
        month = reference_month or date.today().replace(day=1)
        alerts: list[Alert] = []

        alerts.append(self._check_emergency_fund(month))
        alerts.append(self._check_buffer_health(month))
        alerts.extend(self._check_bucket_overspending(month))
        alerts.append(self._check_house_purchase_rule())

        return alerts

    # ------------------------------------------------------------------
    # Individual rules
    # ------------------------------------------------------------------

    def _check_emergency_fund(self, month: date) -> Alert:
        """Rule 1: Emergency Fund behind monthly schedule."""
        row = self._db.execute(
            """
            SELECT COALESCE(SUM(ABS(amount)), 0)
            FROM raw_transactions r
            JOIN transaction_classifications c ON r.id = c.transaction_id
            WHERE c.bucket = 'Emergency Fund'
              AND r.is_internal = FALSE
            """
        ).fetchone()
        total_accumulated = Decimal(str(row[0]))

        # Month 1 = June 2026, month 2 = July 2026, etc.
        months_elapsed = (month.year - 2026) * 12 + month.month - 5
        months_elapsed = max(months_elapsed, 0)
        expected = _EMERGENCY_FUND_MONTHLY * months_elapsed
        behind = expected - total_accumulated

        if behind > _EMERGENCY_FUND_MONTHLY:
            severity: AlertSeverity = "red"
            msg = f"Emergency fund is {behind:,.0f} VND behind schedule"
        elif behind > 0:
            severity = "yellow"
            msg = f"Emergency fund is slightly behind: {behind:,.0f} VND gap"
        else:
            severity = "green"
            msg = f"Emergency fund on track: {total_accumulated:,.0f} / {_EMERGENCY_FUND_TARGET:,.0f} VND"

        return Alert(
            rule="emergency_fund_progress",
            severity=severity,
            message=msg,
            detail={
                "accumulated": float(total_accumulated),
                "expected": float(expected),
                "target": float(_EMERGENCY_FUND_TARGET),
            },
        )

    def _check_buffer_health(self, month: date) -> Alert:
        """Rule 2: Buffer bucket has less than 30% remaining."""
        row = self._db.execute(
            """
            SELECT COALESCE(SUM(ABS(amount)), 0)
            FROM raw_transactions r
            JOIN transaction_classifications c ON r.id = c.transaction_id
            WHERE c.bucket = 'Buffer'
              AND r.is_internal = FALSE
              AND DATE_TRUNC('month', r.date) = DATE_TRUNC('month', DATE(?))
            """,
            [str(month)],
        ).fetchone()
        spent = Decimal(str(row[0]))
        remaining = _BUFFER_MONTHLY - spent
        ratio = remaining / _BUFFER_MONTHLY

        if ratio < _BUFFER_MIN_RATIO:
            severity: AlertSeverity = "red"
            msg = f"Buffer critical: only {remaining:,.0f} VND left ({ratio:.0%} of monthly budget)"
        elif ratio < Decimal("0.50"):
            severity = "yellow"
            msg = f"Buffer at {ratio:.0%} — {remaining:,.0f} VND remaining"
        else:
            severity = "green"
            msg = f"Buffer healthy: {remaining:,.0f} VND remaining ({ratio:.0%})"

        return Alert(
            rule="buffer_health",
            severity=severity,
            message=msg,
            detail={"spent": float(spent), "remaining": float(remaining), "ratio": float(ratio)},
        )

    def _check_bucket_overspending(self, month: date) -> list[Alert]:
        """Rule 3: Any bucket exceeds 120% of its monthly budget."""
        rows = self._db.execute(
            """
            SELECT
                c.bucket,
                COALESCE(SUM(ABS(r.amount)), 0) AS spent,
                b.amount                        AS budget
            FROM transaction_classifications c
            JOIN raw_transactions r ON r.id = c.transaction_id
            JOIN budgets b
              ON b.bucket = c.bucket
             AND DATE_TRUNC('month', b.month) = DATE_TRUNC('month', DATE(?))
            WHERE r.is_internal = FALSE
              AND DATE_TRUNC('month', r.date) = DATE_TRUNC('month', DATE(?))
            GROUP BY c.bucket, b.amount
            """,
            [str(month), str(month)],
        ).fetchall()

        alerts = []
        for bucket, spent_f, budget_f in rows:
            spent = Decimal(str(spent_f))
            budget = Decimal(str(budget_f))
            if budget == 0:
                continue
            ratio = spent / budget
            if ratio > _OVERSPEND_THRESHOLD:
                alerts.append(Alert(
                    rule="bucket_overspend",
                    severity="red",
                    message=f"{bucket} overspent: {spent:,.0f} VND ({ratio:.0%} of {budget:,.0f} budget)",
                    detail={"bucket": bucket, "spent": float(spent), "budget": float(budget), "ratio": float(ratio)},
                ))
        return alerts

    def _check_house_purchase_rule(self) -> Alert:
        """Rule 4: House purchase condition — Saving ≥ 200M AND Emergency Fund ≥ 50M."""
        row = self._db.execute(
            """
            SELECT
                SUM(CASE WHEN c.bucket = 'Saving'         THEN ABS(r.amount) ELSE 0 END) AS saving,
                SUM(CASE WHEN c.bucket = 'Emergency Fund' THEN ABS(r.amount) ELSE 0 END) AS ef
            FROM raw_transactions r
            JOIN transaction_classifications c ON r.id = c.transaction_id
            WHERE r.is_internal = FALSE
            """
        ).fetchone()

        saving = Decimal(str(row[0] or 0))
        ef = Decimal(str(row[1] or 0))

        saving_ok = saving >= _HOUSE_SAVING_TARGET
        ef_ok = ef >= _EMERGENCY_FUND_TARGET

        if saving_ok and ef_ok:
            severity: AlertSeverity = "green"
            msg = "House purchase condition MET — Saving ≥ 200M and Emergency Fund ≥ 50M"
        else:
            severity = "yellow"
            gaps = []
            if not saving_ok:
                gaps.append(f"Saving: {saving:,.0f} / {_HOUSE_SAVING_TARGET:,.0f}")
            if not ef_ok:
                gaps.append(f"Emergency Fund: {ef:,.0f} / {_EMERGENCY_FUND_TARGET:,.0f}")
            msg = "House purchase condition NOT met — " + " | ".join(gaps)

        return Alert(
            rule="house_purchase_rule",
            severity=severity,
            message=msg,
            detail={"saving": float(saving), "emergency_fund": float(ef)},
        )
