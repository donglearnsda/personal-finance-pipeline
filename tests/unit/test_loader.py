"""Unit tests for TransactionLoader — insert, dedup, classification upsert."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src.ingestion.classifier import ClassificationResult
from src.ingestion.loader import TransactionLoader
from src.ingestion.parsers.base_parser import RawTransaction


def _make_txn(email_id: str, amount: float = -100_000, is_internal: bool = False) -> RawTransaction:
    return RawTransaction(
        email_id=email_id,
        date=date(2026, 6, 1),
        amount=Decimal(str(amount)),
        description="Test transaction",
        account="VCB",
        raw_text="raw",
        is_internal=is_internal,
    )


@pytest.mark.unit
class TestLoadRaw:
    def test_insert_new_transactions(self, clean_db):
        loader = TransactionLoader(clean_db)
        inserted = loader.load_raw([_make_txn("e1"), _make_txn("e2")])
        assert inserted == 2

    def test_dedup_on_email_id(self, clean_db):
        loader = TransactionLoader(clean_db)
        loader.load_raw([_make_txn("dup1")])
        second_insert = loader.load_raw([_make_txn("dup1")])  # same email_id
        assert second_insert == 0

    def test_empty_list_returns_zero(self, clean_db):
        loader = TransactionLoader(clean_db)
        assert loader.load_raw([]) == 0

    def test_internal_transactions_stored(self, clean_db):
        loader = TransactionLoader(clean_db)
        loader.load_raw([_make_txn("internal1", is_internal=True)])
        row = clean_db.execute(
            "SELECT is_internal FROM raw_transactions WHERE email_id = 'internal1'"
        ).fetchone()
        assert row is not None
        assert row[0] is True

    def test_partial_dedup(self, clean_db):
        loader = TransactionLoader(clean_db)
        loader.load_raw([_make_txn("p1"), _make_txn("p2")])
        # p1 is duplicate, p3 is new
        inserted = loader.load_raw([_make_txn("p1"), _make_txn("p3")])
        assert inserted == 1


@pytest.mark.unit
class TestLoadClassifications:
    def test_upsert_classification(self, clean_db):
        loader = TransactionLoader(clean_db)
        loader.load_raw([_make_txn("cls1")])
        txn_id = clean_db.execute(
            "SELECT id FROM raw_transactions WHERE email_id = 'cls1'"
        ).fetchone()[0]

        result = ClassificationResult(
            transaction_id=txn_id,
            bucket="Variable Cost",
            confidence=0.95,
            reasoning="Food",
            needs_review=False,
        )
        count = loader.load_classifications([result])
        assert count == 1

    def test_reclassification_overwrites(self, clean_db):
        loader = TransactionLoader(clean_db)
        loader.load_raw([_make_txn("reclassify1")])
        txn_id = clean_db.execute(
            "SELECT id FROM raw_transactions WHERE email_id = 'reclassify1'"
        ).fetchone()[0]

        loader.load_classifications([ClassificationResult(
            transaction_id=txn_id, bucket="Buffer", confidence=0.5,
            reasoning="Unsure", needs_review=True,
        )])
        loader.load_classifications([ClassificationResult(
            transaction_id=txn_id, bucket="Variable Cost", confidence=0.92,
            reasoning="Food after review", needs_review=False,
        )])

        row = clean_db.execute(
            "SELECT bucket, needs_review FROM transaction_classifications WHERE transaction_id = ?",
            [txn_id],
        ).fetchone()
        assert row[0] == "Variable Cost"
        assert row[1] is False

    def test_empty_list_returns_zero(self, clean_db):
        loader = TransactionLoader(clean_db)
        assert loader.load_classifications([]) == 0


@pytest.mark.unit
class TestGetUnclassified:
    def test_returns_unclassified_only(self, clean_db):
        loader = TransactionLoader(clean_db)
        loader.load_raw([_make_txn("unclf1"), _make_txn("unclf2")])

        # Classify only unclf1
        txn_id = clean_db.execute(
            "SELECT id FROM raw_transactions WHERE email_id = 'unclf1'"
        ).fetchone()[0]
        loader.load_classifications([ClassificationResult(
            transaction_id=txn_id, bucket="Variable Cost", confidence=0.9,
            reasoning="test", needs_review=False,
        )])

        unclassified = loader.get_unclassified()
        ids = {u["id"] for u in unclassified}
        assert txn_id not in ids  # classified → should not appear

    def test_internal_not_in_unclassified(self, clean_db):
        loader = TransactionLoader(clean_db)
        loader.load_raw([_make_txn("internal_excl", is_internal=True)])
        unclassified = loader.get_unclassified()
        email_ids = {u.get("email_id") for u in unclassified}
        assert "internal_excl" not in email_ids
