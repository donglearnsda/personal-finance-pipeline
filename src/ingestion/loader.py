"""Load parsed transactions and classification results into DuckDB."""

from __future__ import annotations

import logging
from typing import Sequence

from src.ingestion.classifier import ClassificationResult
from src.ingestion.parsers.base_parser import RawTransaction
from src.utils.db import DBManager, get_db

logger = logging.getLogger(__name__)


class TransactionLoader:
    """Insert raw transactions and LLM classifications into DuckDB."""

    def __init__(self, db: DBManager | None = None) -> None:
        self._db = db or get_db()

    # ------------------------------------------------------------------
    # Raw transactions
    # ------------------------------------------------------------------

    def load_raw(self, transactions: Sequence[RawTransaction]) -> int:
        """Bulk-insert transactions, skipping duplicates (by email_id).

        Returns the number of newly inserted rows.
        """
        if not transactions:
            return 0

        email_ids = [txn.email_id for txn in transactions]

        with self._db.get_connection() as conn:
            # DuckDB has no changes() — resolve dedup in Python before inserting
            placeholders = ", ".join(["?"] * len(email_ids))
            existing = {
                row[0]
                for row in conn.execute(
                    f"SELECT email_id FROM raw_transactions WHERE email_id IN ({placeholders})",
                    email_ids,
                ).fetchall()
            }

            new_rows = [
                (
                    str(txn.date),
                    float(txn.amount),
                    txn.description,
                    txn.account,
                    txn.email_id,
                    txn.raw_text,
                    txn.is_internal,
                    txn.credit_account,
                )
                for txn in transactions
                if txn.email_id not in existing
            ]

            if new_rows:
                conn.executemany(
                    """
                    INSERT INTO raw_transactions
                        (date, amount, description, account, email_id, raw_text, is_internal, credit_account)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    new_rows,
                )

        inserted = len(new_rows)
        logger.info(
            "Loaded %d new raw transactions (skipped %d duplicates)",
            inserted,
            len(transactions) - inserted,
        )
        return inserted

    # ------------------------------------------------------------------
    # Classifications
    # ------------------------------------------------------------------

    def load_classifications(self, results: Sequence[ClassificationResult]) -> int:
        """Upsert LLM classification results into transaction_classifications."""
        if not results:
            return 0

        rows = [
            (
                r.transaction_id,
                r.bucket,
                float(r.confidence),
                r.reasoning,
                r.needs_review,
            )
            for r in results
        ]

        with self._db.get_connection() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO transaction_classifications
                    (transaction_id, bucket, confidence, reasoning, needs_review)
                VALUES (?, ?, ?, ?, ?)
                """,
                rows,
            )

        logger.info("Upserted %d classification results", len(rows))
        return len(rows)

    def update_event_ids(self, event_assignments: dict[int, int | None]) -> int:
        """Write event_id back to transaction_classifications for event-bucket transactions."""
        updates = [
            (event_id, txn_id)
            for txn_id, event_id in event_assignments.items()
            if event_id is not None
        ]
        if not updates:
            return 0
        with self._db.get_connection() as conn:
            conn.executemany(
                "UPDATE transaction_classifications SET event_id = ? WHERE transaction_id = ?",
                updates,
            )
        logger.info("Updated event_id for %d transactions", len(updates))
        return len(updates)

    def get_active_planned_events(self) -> list[dict]:
        """Return non-cancelled planned events for event-assignment prompt."""
        with self._db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, name, bucket, planned_month, notes
                FROM planned_events
                WHERE status != 'cancelled'
                ORDER BY planned_month
                """
            ).fetchall()
        cols = ["id", "name", "bucket", "planned_month", "notes"]
        return [dict(zip(cols, row)) for row in rows]

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def get_unclassified(self, limit: int = 500) -> list[dict]:
        """Return raw transactions that have no classification yet."""
        with self._db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT r.id, r.date, r.amount, r.description, r.account, r.credit_account
                FROM raw_transactions r
                LEFT JOIN transaction_classifications c ON r.id = c.transaction_id
                WHERE c.transaction_id IS NULL
                  AND r.is_internal = FALSE
                ORDER BY r.date DESC
                LIMIT ?
                """,
                [limit],
            ).fetchall()

        cols = ["id", "date", "amount", "description", "account", "credit_account"]
        return [dict(zip(cols, row)) for row in rows]
