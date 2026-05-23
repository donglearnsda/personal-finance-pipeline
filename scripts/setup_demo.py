"""Populate data/demo.duckdb with sample_transactions.csv for screenshot purposes."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from src.utils.db import DBManager

SAMPLE_CSV = _ROOT / "data" / "sample_transactions.csv"
DEMO_DB    = _ROOT / "data" / "demo.duckdb"


def main() -> None:
    print(f"Creating demo DB at {DEMO_DB}")
    db = DBManager(db_path=str(DEMO_DB))
    db.init_schema()

    with db.get_connection() as conn:
        # Load sample_transactions.csv
        with SAMPLE_CSV.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))

        # Insert into raw_transactions
        raw_rows = [
            (
                row["date"],
                float(row["amount"]),
                row["description"],
                row["account"],
                f"sample_email_{row['id']}",   # fake email_id
                row["description"],             # raw_text
                False,                          # is_internal
                None,                           # credit_account
            )
            for row in rows
        ]
        conn.executemany(
            """
            INSERT OR IGNORE INTO raw_transactions
                (date, amount, description, account, email_id, raw_text, is_internal, credit_account)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            raw_rows,
        )

        # Get inserted IDs (matched by email_id)
        id_map = {
            row[1]: row[0]
            for row in conn.execute(
                "SELECT id, email_id FROM raw_transactions"
            ).fetchall()
        }

        # Insert classifications
        class_rows = [
            (
                id_map[f"sample_email_{row['id']}"],
                row["bucket"],
                float(row["confidence"]),
                f"Sample: {row['description']}",
                row["needs_review"].lower() == "true",
            )
            for row in rows
            if f"sample_email_{row['id']}" in id_map
        ]
        conn.executemany(
            """
            INSERT OR REPLACE INTO transaction_classifications
                (transaction_id, bucket, confidence, reasoning, needs_review)
            VALUES (?, ?, ?, ?, ?)
            """,
            class_rows,
        )

        # Seed a planned event so the Planned Events section shows data
        conn.execute("""
            INSERT OR IGNORE INTO planned_events
                (name, bucket, planned_month, target_amount, notes)
            VALUES
                ('Đà Nẵng Trip', 'Traveling',   '2026-08-01', 4500000, '2 nights hotel + flights'),
                ('HN Marathon',  'Sport Event',  '2026-09-01',  800000, 'race entry + gear'),
                ('Wedding gift', 'Gift',         '2026-06-01', 1400000, NULL)
        """)

        txn_count  = conn.execute("SELECT COUNT(*) FROM raw_transactions").fetchone()[0]
        cls_count  = conn.execute("SELECT COUNT(*) FROM transaction_classifications").fetchone()[0]
        ev_count   = conn.execute("SELECT COUNT(*) FROM planned_events").fetchone()[0]

    print(f"  raw_transactions:          {txn_count}")
    print(f"  transaction_classifications: {cls_count}")
    print(f"  planned_events:            {ev_count}")
    print("Demo DB ready.")


if __name__ == "__main__":
    main()
