"""Integration tests: parser → loader → DB round-trip."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src.ingestion.loader import TransactionLoader
from src.ingestion.parsers.base_parser import RawTransaction
from src.ingestion.parsers.timo_parser import TimoParser
from src.ingestion.parsers.vcb_parser import VCBParser


class TestLoaderRoundtrip:
    def test_load_and_dedup(self, in_memory_db):
        loader = TransactionLoader(in_memory_db)
        txns = [
            RawTransaction(
                email_id="test_email_1",
                date=date(2026, 6, 1),
                amount=Decimal("-85000"),
                description="Bun bo test",
                account="VCB",
                raw_text="raw",
            ),
            RawTransaction(
                email_id="test_email_2",
                date=date(2026, 6, 2),
                amount=Decimal("-2500000"),
                description="Emergency fund",
                account="TIMO",
                raw_text="raw",
            ),
        ]
        inserted = loader.load_raw(txns)
        assert inserted == 2

        # Re-insert same transactions — should be 0 new rows (dedup)
        duplicates = loader.load_raw(txns)
        assert duplicates == 0

    def test_internal_transactions_excluded_from_unclassified(self, in_memory_db):
        loader = TransactionLoader(in_memory_db)
        internal_txn = RawTransaction(
            email_id="test_internal_1",
            date=date(2026, 6, 3),
            amount=Decimal("3293000"),
            description="VCB to Timo transfer",
            account="TIMO",
            raw_text="raw",
            is_internal=True,
        )
        loader.load_raw([internal_txn])
        unclassified = loader.get_unclassified()
        ids = [u["id"] for u in unclassified]
        # Internal transactions should not appear in the unclassified queue
        assert all(u["description"] != "VCB to Timo transfer" for u in unclassified)

    def test_classification_upsert(self, in_memory_db):
        from src.ingestion.classifier import ClassificationResult

        loader = TransactionLoader(in_memory_db)
        txn = RawTransaction(
            email_id="test_classify_1",
            date=date(2026, 6, 4),
            amount=Decimal("-100000"),
            description="Test transaction",
            account="VCB",
            raw_text="raw",
        )
        loader.load_raw([txn])

        unclassified = loader.get_unclassified()
        assert len(unclassified) >= 1

        txn_id = next(u["id"] for u in unclassified if u["description"] == "Test transaction")
        result = ClassificationResult(
            transaction_id=txn_id,
            bucket="Variable Cost",
            confidence=0.92,
            reasoning="Food expense",
            needs_review=False,
        )
        count = loader.load_classifications([result])
        assert count == 1

        # After classification, should not appear in unclassified list
        remaining = loader.get_unclassified()
        assert all(u["id"] != txn_id for u in remaining)


class TestParserToLoader:
    def test_vcb_parser_output_is_loadable(self, in_memory_db, sample_vcb_html):
        parser = VCBParser()
        txn = parser.parse("vcb_integration_1", body="", html_body=sample_vcb_html)
        assert txn is not None

        loader = TransactionLoader(in_memory_db)
        inserted = loader.load_raw([txn])
        assert inserted == 1

    def test_timo_parser_output_is_loadable(self, in_memory_db, sample_timo_debit_text):
        parser = TimoParser()
        txn = parser.parse("timo_integration_1", body=sample_timo_debit_text)
        assert txn is not None

        loader = TransactionLoader(in_memory_db)
        inserted = loader.load_raw([txn])
        assert inserted == 1
