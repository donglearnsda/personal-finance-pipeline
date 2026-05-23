"""Unit tests for DBManager — schema creation, queries, dedup."""

from __future__ import annotations

import pytest

from src.utils.db import DBManager


@pytest.mark.unit
class TestDBManagerSchema:
    def test_all_tables_created(self, clean_db):
        tables = clean_db.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
        names = {row[0] for row in tables}
        assert {"raw_transactions", "transaction_classifications", "budgets",
                "planned_events", "checkpoints"}.issubset(names)

    def test_budgets_seeded_with_correct_count(self, clean_db):
        count = clean_db.execute("SELECT COUNT(*) FROM budgets").fetchone()[0]
        assert count == 8

    def test_sport_event_bucket_in_budgets(self, clean_db):
        row = clean_db.execute(
            "SELECT bucket FROM budgets WHERE bucket = 'Sport Event' LIMIT 1"
        ).fetchone()
        assert row is not None, "Sport Event bucket missing from seeded budgets"

    def test_event_buckets_have_zero_baseline(self, clean_db):
        rows = clean_db.execute(
            "SELECT bucket, amount FROM budgets WHERE bucket IN ('Traveling','Sport Event','Gift')"
        ).fetchall()
        for bucket, amount in rows:
            assert float(amount) == 0.0, f"{bucket} should have 0 baseline (event-based)"

    def test_init_schema_is_idempotent(self, clean_db):
        """Calling init_schema twice should not raise or duplicate rows."""
        clean_db.init_schema()
        count = clean_db.execute("SELECT COUNT(*) FROM budgets").fetchone()[0]
        assert count == 8  # still 8, not 16


@pytest.mark.unit
class TestDBManagerHelpers:
    def test_execute_returns_result(self, clean_db):
        result = clean_db.execute("SELECT 42 AS answer")
        row = result.fetchone()
        assert row[0] == 42

    def test_fetch_df_returns_dataframe(self, clean_db):
        import pandas as pd
        df = clean_db.fetch_df("SELECT * FROM budgets")
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 8

    def test_execute_with_params(self, clean_db):
        row = clean_db.execute(
            "SELECT amount FROM budgets WHERE bucket = ?", ["Emergency Fund"]
        ).fetchone()
        assert row is not None
        assert float(row[0]) == 2_500_000

    def test_get_db_singleton(self):
        from src.utils.db import get_db
        db1 = get_db()
        db2 = get_db()
        assert db1 is db2
