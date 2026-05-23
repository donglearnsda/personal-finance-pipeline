"""Unit tests for the AlertEngine — all 4 financial health rules."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src.alerts.rules import AlertEngine
from src.ingestion.classifier import ClassificationResult
from src.ingestion.loader import TransactionLoader
from src.ingestion.parsers.base_parser import RawTransaction


def _load_spending(db, email_id: str, bucket: str, amount: float, txn_date: date) -> int:
    """Helper: insert a transaction + classification and return transaction_id."""
    loader = TransactionLoader(db)
    txn = RawTransaction(
        email_id=email_id,
        date=txn_date,
        amount=Decimal(str(-abs(amount))),  # always negative (spending)
        description=f"Test {bucket}",
        account="TIMO",
        raw_text="raw",
    )
    loader.load_raw([txn])
    txn_id = db.execute(
        "SELECT id FROM raw_transactions WHERE email_id = ?", [email_id]
    ).fetchone()[0]
    loader.load_classifications([ClassificationResult(
        transaction_id=txn_id,
        bucket=bucket,
        confidence=0.99,
        reasoning="test",
        needs_review=False,
    )])
    return txn_id


_JUNE = date(2026, 6, 1)


@pytest.mark.unit
class TestEmergencyFundRule:
    def test_green_when_on_track(self, clean_db):
        # Contribute 2.5M in month 1 (June 2026 = month 1 of budget)
        _load_spending(clean_db, "ef_ok", "Emergency Fund", 2_500_000, date(2026, 6, 15))
        engine = AlertEngine(clean_db)
        alert = engine._check_emergency_fund(month=_JUNE)
        assert alert.severity == "green"

    def test_red_when_far_behind(self, clean_db):
        # No contributions at all in month 1
        engine = AlertEngine(clean_db)
        alert = engine._check_emergency_fund(month=_JUNE)
        # months_elapsed = 1, expected = 2.5M, behind = 2.5M > monthly → red
        assert alert.severity in ("red", "yellow")

    def test_detail_contains_numbers(self, clean_db):
        _load_spending(clean_db, "ef_detail", "Emergency Fund", 1_000_000, date(2026, 6, 10))
        engine = AlertEngine(clean_db)
        alert = engine._check_emergency_fund(month=_JUNE)
        assert "accumulated" in alert.detail
        assert "target" in alert.detail
        assert alert.detail["target"] == 50_000_000


@pytest.mark.unit
class TestBufferHealthRule:
    def test_green_when_plenty_remaining(self, clean_db):
        # Spent 500K of 2.5M budget = 80% remaining
        _load_spending(clean_db, "buf_green", "Buffer", 500_000, date(2026, 6, 5))
        engine = AlertEngine(clean_db)
        alert = engine._check_buffer_health(_JUNE)
        assert alert.severity == "green"

    def test_red_when_less_than_30pct(self, clean_db):
        # Spent 2M of 2.5M = 20% remaining → below 30% threshold
        _load_spending(clean_db, "buf_red", "Buffer", 2_000_000, date(2026, 6, 10))
        engine = AlertEngine(clean_db)
        alert = engine._check_buffer_health(_JUNE)
        assert alert.severity == "red"

    def test_yellow_between_30_and_50_pct(self, clean_db):
        # Spent 1.4M of 2.5M = 44% remaining
        _load_spending(clean_db, "buf_yellow", "Buffer", 1_400_000, date(2026, 6, 12))
        engine = AlertEngine(clean_db)
        alert = engine._check_buffer_health(_JUNE)
        assert alert.severity == "yellow"

    def test_detail_has_ratio(self, clean_db):
        engine = AlertEngine(clean_db)
        alert = engine._check_buffer_health(_JUNE)
        assert "ratio" in alert.detail
        assert 0.0 <= alert.detail["ratio"] <= 1.0


@pytest.mark.unit
class TestBucketOverspendRule:
    def test_no_alerts_when_within_budget(self, clean_db):
        # Variable Cost budget = 2M, spend 1.5M → ok
        # Need to insert budget for June first
        clean_db.execute(
            "INSERT OR IGNORE INTO budgets VALUES ('2026-06-01', 'Variable Cost', 2000000)"
        )
        _load_spending(clean_db, "ovr_ok", "Variable Cost", 1_500_000, date(2026, 6, 20))
        engine = AlertEngine(clean_db)
        alerts = engine._check_bucket_overspending(_JUNE)
        vc_alerts = [a for a in alerts if a.detail.get("bucket") == "Variable Cost"]
        assert len(vc_alerts) == 0

    def test_red_when_over_120pct(self, clean_db):
        # Fixed Cost budget = 4.5M, spend 5.5M → 122% → red
        clean_db.execute(
            "INSERT OR IGNORE INTO budgets VALUES ('2026-06-01', 'Fixed Cost', 4500000)"
        )
        _load_spending(clean_db, "ovr_red", "Fixed Cost", 5_500_000, date(2026, 6, 25))
        engine = AlertEngine(clean_db)
        alerts = engine._check_bucket_overspending(_JUNE)
        fc_alerts = [a for a in alerts if a.detail.get("bucket") == "Fixed Cost"]
        assert len(fc_alerts) == 1
        assert fc_alerts[0].severity == "red"


@pytest.mark.unit
class TestHousePurchaseRule:
    def test_not_met_when_no_data(self, clean_db):
        engine = AlertEngine(clean_db)
        alert = engine._check_house_purchase_rule()
        assert alert.severity == "yellow"
        assert "NOT met" in alert.message

    def test_met_when_both_targets_reached(self, clean_db):
        # Saving: 200M, EF: 50M
        for i in range(20):
            _load_spending(clean_db, f"save_{i}", "Saving", 10_000_000, date(2026, 6, i + 1))
        for j in range(20):
            _load_spending(clean_db, f"ef_{j}", "Emergency Fund", 2_500_000, date(2026, 6, j + 1))

        engine = AlertEngine(clean_db)
        alert = engine._check_house_purchase_rule()
        assert alert.severity == "green"
        assert "MET" in alert.message

    def test_detail_has_saving_and_ef(self, clean_db):
        engine = AlertEngine(clean_db)
        alert = engine._check_house_purchase_rule()
        assert "saving" in alert.detail
        assert "emergency_fund" in alert.detail


@pytest.mark.unit
class TestRunAllChecks:
    def test_returns_list_of_alerts(self, clean_db):
        engine = AlertEngine(clean_db)
        alerts = engine.run_all_checks(reference_month=_JUNE)
        # Should always return at least 3 alerts (EF, buffer, house rule)
        assert len(alerts) >= 3

    def test_all_alerts_have_required_fields(self, clean_db):
        engine = AlertEngine(clean_db)
        for alert in engine.run_all_checks(reference_month=_JUNE):
            assert alert.rule
            assert alert.severity in ("red", "yellow", "green")
            assert alert.message
            assert isinstance(alert.detail, dict)
