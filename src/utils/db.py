"""DuckDB connection manager and schema initialisation."""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator

import duckdb
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

_DUCKDB_PATH = os.getenv("DUCKDB_PATH", "data/finance.duckdb")

# DDL executed once on init_schema()
_SCHEMA_SQL = """
-- ── Sequences ─────────────────────────────────────────────────────────────────
CREATE SEQUENCE IF NOT EXISTS seq_raw_transactions_id START 1;
CREATE SEQUENCE IF NOT EXISTS seq_planned_events_id   START 1;

-- ── raw_transactions ──────────────────────────────────────────────────────────
-- Immutable audit log. One row per bank email. Never updated after insert.
-- email_id (Gmail message ID) is the deduplication key.
CREATE TABLE IF NOT EXISTS raw_transactions (
    id              INTEGER   DEFAULT nextval('seq_raw_transactions_id') PRIMARY KEY,
    date            DATE      NOT NULL,
    amount          DECIMAL(15, 2) NOT NULL,  -- negative = spending, positive = income
    description     TEXT,
    account         VARCHAR(50),              -- 'VCB' | 'TIMO'
    email_id        TEXT      UNIQUE NOT NULL,
    raw_text        TEXT,
    is_internal     BOOLEAN   DEFAULT FALSE,  -- TRUE = own-account transfer, excluded from analysis
    credit_account  VARCHAR(50),              -- destination account number (VCB transfers only)
    ingested_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ── planned_events ────────────────────────────────────────────────────────────
-- Specific, named spending events with a target amount and expected month.
-- Used for buckets that are irregular/event-driven: Traveling, Sport Event, Gift.
-- spending_start_date defines when disbursements begin (e.g. buying tickets early);
-- all matching-bucket transactions from spending_start_date to end of planned_month
-- are counted toward this event's actual spend.
-- Must be defined before transaction_classifications (FK reference).
CREATE TABLE IF NOT EXISTS planned_events (
    id                   INTEGER   DEFAULT nextval('seq_planned_events_id') PRIMARY KEY,
    name                 TEXT      NOT NULL,           -- "Đà Nẵng Q3 2026", "HN Marathon 10K"
    bucket               VARCHAR(100) NOT NULL,
    planned_month        DATE      NOT NULL,           -- first day of the target month
    spending_start_date  DATE,                         -- when disbursements begin (optional, defaults to planned_month)
    target_amount        DECIMAL(15, 2) NOT NULL,      -- expected total spend (VND)
    actual_amount        DECIMAL(15, 2),               -- deprecated: use dbt model live computation
    status               VARCHAR(20) DEFAULT 'planned',-- planned | completed | cancelled
    notes                TEXT,
    created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ── transaction_classifications ───────────────────────────────────────────────
-- LLM output stored separately from raw_transactions so re-classification
-- (e.g. after prompt tuning) never touches the source-of-truth table.
-- event_id: for event-bucket transactions (Traveling/Gift/Sport Event), the LLM
-- also assigns the transaction to a specific planned_event. NULL = window fallback.
CREATE TABLE IF NOT EXISTS transaction_classifications (
    transaction_id INTEGER PRIMARY KEY REFERENCES raw_transactions(id),
    bucket         VARCHAR(100) NOT NULL,
    confidence     DECIMAL(4, 3) NOT NULL,
    reasoning      TEXT,
    needs_review   BOOLEAN DEFAULT FALSE,   -- TRUE when confidence < 0.8
    event_id       INTEGER REFERENCES planned_events(id),  -- NULL = use window fallback
    classified_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ── budgets ───────────────────────────────────────────────────────────────────
-- Monthly baseline allocation for RECURRING buckets (Fixed Cost, Variable Cost,
-- Buffer, Emergency Fund, Saving). Event-driven buckets (Traveling, Sport Event,
-- Gift) keep a small baseline here but their real targets live in planned_events.
CREATE TABLE IF NOT EXISTS budgets (
    month   DATE          NOT NULL,
    bucket  VARCHAR(100)  NOT NULL,
    amount  DECIMAL(15, 2) NOT NULL,
    PRIMARY KEY (month, bucket)
);

-- ── checkpoints ───────────────────────────────────────────────────────────────
-- Snapshot of long-term goal status (emergency fund, house purchase rule).
-- Written by the weekly_transform flow; used to show goal history in dashboard.
CREATE TABLE IF NOT EXISTS checkpoints (
    id               INTEGER PRIMARY KEY,
    checkpoint_type  VARCHAR(50),  -- 'emergency_fund' | 'house_purchase'
    target_date      DATE,
    condition        TEXT,
    status           VARCHAR(20),  -- 'met' | 'not_met' | 'on_track' | 'behind'
    checked_at       TIMESTAMP
);
"""

_SEED_BUDGETS_SQL = """
-- Monthly baseline (recurring buckets use full allocation;
-- event-driven buckets use 0 as baseline — real budgets are in planned_events)
INSERT OR IGNORE INTO budgets (month, bucket, amount) VALUES
    ('2026-06-01', 'Fixed Cost',      4500000),
    ('2026-06-01', 'Variable Cost',   2000000),
    ('2026-06-01', 'Gift',                  0),  -- event-based, see planned_events
    ('2026-06-01', 'Traveling',             0),  -- event-based, see planned_events
    ('2026-06-01', 'Sport Event',           0),  -- event-based, see planned_events
    ('2026-06-01', 'Buffer',          2500000),
    ('2026-06-01', 'Emergency Fund',  2500000),
    ('2026-06-01', 'Saving',         10500000);
"""


class DBManager:
    """Thin wrapper around a DuckDB connection.

    Keeps a single persistent connection per process. Thread-safety is handled
    by DuckDB's internal locking on the file-based database.
    """

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path or _DUCKDB_PATH
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn: duckdb.DuckDBPyConnection | None = None

    # ------------------------------------------------------------------
    # Connection helpers
    # ------------------------------------------------------------------

    def _get_conn(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._conn = duckdb.connect(self._db_path)
            logger.debug("Opened DuckDB connection: %s", self._db_path)
        return self._conn

    @contextmanager
    def get_connection(self) -> Generator[duckdb.DuckDBPyConnection, None, None]:
        """Yield the shared DuckDB connection."""
        conn = self._get_conn()
        try:
            yield conn
        except Exception:
            logger.exception("DuckDB query failed")
            raise

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            logger.debug("DuckDB connection closed")

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def init_schema(self) -> None:
        """Create all tables and seed default budgets if they don't exist."""
        with self.get_connection() as conn:
            conn.execute(_SCHEMA_SQL)
            conn.execute(_SEED_BUDGETS_SQL)
            # Migrations — idempotent ALTER TABLEs for columns added after initial release
            for migration in [
                "ALTER TABLE planned_events ADD COLUMN spending_start_date DATE",
                "ALTER TABLE raw_transactions ADD COLUMN credit_account VARCHAR(50)",
                "ALTER TABLE transaction_classifications ADD COLUMN event_id INTEGER",
            ]:
                try:
                    conn.execute(migration)
                except Exception:
                    pass  # column already exists
        logger.info("Schema initialised at %s", self._db_path)

    # ------------------------------------------------------------------
    # Convenience query helpers
    # ------------------------------------------------------------------

    def execute(self, sql: str, params: list[Any] | None = None) -> duckdb.DuckDBPyRelation:
        """Execute a SQL statement and return the relation."""
        with self.get_connection() as conn:
            return conn.execute(sql, params or [])

    def fetch_df(self, sql: str, params: list[Any] | None = None):
        """Execute a SQL query and return a pandas DataFrame."""
        with self.get_connection() as conn:
            return conn.execute(sql, params or []).df()


# Module-level singleton for convenience
_default_manager: DBManager | None = None


def get_db() -> DBManager:
    """Return the process-wide DBManager singleton."""
    global _default_manager
    if _default_manager is None:
        _default_manager = DBManager()
    return _default_manager
