"""Prefect flow: fetch emails → parse → load raw → classify → load classifications."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, timedelta

from dotenv import load_dotenv
from prefect import flow, get_run_logger, task
from prefect.cache_policies import NO_CACHE

from src.ingestion.classifier import TransactionClassifier
from src.ingestion.gmail_client import GmailClient
from src.ingestion.loader import TransactionLoader
from src.ingestion.parsers.base_parser import RawTransaction
from src.ingestion.parsers.timo_parser import TimoParser
from src.ingestion.parsers.vcb_parser import VCBParser
from src.utils.db import DBManager

load_dotenv()


# ─── Tasks ────────────────────────────────────────────────────────────────────

@task(name="fetch-bank-emails", retries=2, retry_delay_seconds=30)
def fetch_emails(after_days: int = 7) -> list[tuple[str, str, str, str | None]]:
    """Fetch VCB + Timo emails from Gmail.

    Returns a list of (message_id, bank, plain_body, html_body).
    """
    logger = get_run_logger()
    after_date = (date.today() - timedelta(days=after_days)).strftime("%Y/%m/%d")
    logger.info("Fetching emails after %s", after_date)

    client = GmailClient()
    emails = list(client.iter_all_bank_emails(after_date=after_date))
    logger.info("Fetched %d emails", len(emails))
    return emails


@task(name="parse-emails")
def parse_emails(
    emails: list[tuple[str, str, str, str | None]]
) -> list[RawTransaction]:
    """Parse raw email content into structured RawTransaction objects."""
    logger = get_run_logger()
    vcb_parser = VCBParser()
    timo_parser = TimoParser()
    transactions: list[RawTransaction] = []

    for email_id, bank, plain, html in emails:
        parser = vcb_parser if bank == "VCB" else timo_parser
        try:
            txn = parser.parse(email_id=email_id, body=plain, html_body=html)
            if txn is None:
                logger.debug("Parser returned None for %s email %s — skipping", bank, email_id)
                continue
            transactions.append(txn)
        except Exception:
            logger.exception("Failed to parse %s email %s", bank, email_id)

    non_internal = [t for t in transactions if not t.is_internal]
    logger.info(
        "Parsed %d transactions (%d internal transfers excluded)",
        len(non_internal),
        len(transactions) - len(non_internal),
    )
    return transactions  # keep internal flagged; loader handles is_internal


@task(name="load-raw-transactions", cache_policy=NO_CACHE)
def load_raw(transactions: list[RawTransaction], db: DBManager | None = None) -> int:
    """Insert new transactions into raw_transactions (dedup by email_id)."""
    logger = get_run_logger()
    loader = TransactionLoader(db)
    inserted = loader.load_raw(transactions)
    logger.info("Inserted %d new raw transactions", inserted)
    return inserted


@task(name="classify-transactions", retries=1, retry_delay_seconds=10, cache_policy=NO_CACHE)
def classify_transactions(db: DBManager | None = None) -> list[dict]:
    """Classify all unclassified non-internal transactions via Claude API."""
    logger = get_run_logger()
    loader = TransactionLoader(db)
    unclassified = loader.get_unclassified(limit=500)

    if not unclassified:
        logger.info("No unclassified transactions — skipping LLM step")
        return []

    logger.info("Classifying %d transactions", len(unclassified))
    classifier = TransactionClassifier()
    results = classifier.classify_batch(unclassified)

    needs_review = sum(1 for r in results if r.needs_review)
    if needs_review:
        logger.warning("%d transactions flagged for manual review (low confidence)", needs_review)

    return [r.model_dump() for r in results]


@task(name="assign-events", cache_policy=NO_CACHE)
def assign_events(db: DBManager | None = None) -> int:
    """For event-bucket transactions, ask LLM which planned event each belongs to."""
    logger = get_run_logger()
    loader = TransactionLoader(db)
    planned_events = loader.get_active_planned_events()
    if not planned_events:
        logger.info("No planned events — skipping event assignment")
        return 0

    _EVENT_BUCKETS = ("Traveling", "Gift", "Sport Event")
    with (db or loader._db).get_connection() as conn:
        rows = conn.execute(
            """
            SELECT r.id, r.date, r.amount, r.description, r.account, c.bucket
            FROM raw_transactions r
            JOIN transaction_classifications c ON r.id = c.transaction_id
            WHERE c.bucket IN ('Traveling', 'Gift', 'Sport Event')
              AND c.event_id IS NULL
              AND r.is_internal = FALSE
            ORDER BY r.date DESC
            LIMIT 200
            """
        ).fetchall()

    if not rows:
        logger.info("No unassigned event-bucket transactions")
        return 0

    cols = ["id", "date", "amount", "description", "account", "bucket"]
    transactions = [dict(zip(cols, row)) for row in rows]
    logger.info("Assigning events for %d event-bucket transactions", len(transactions))

    classifier = TransactionClassifier()
    assignments = classifier.assign_event_ids(transactions, planned_events)
    assigned = loader.update_event_ids(assignments)
    logger.info("Assigned event_id to %d transactions", assigned)
    return assigned


@task(name="load-classifications", cache_policy=NO_CACHE)
def load_classifications(result_dicts: list[dict], db: DBManager | None = None) -> int:
    """Persist classification results to DuckDB."""
    from src.ingestion.classifier import ClassificationResult

    loader = TransactionLoader(db)
    results = [ClassificationResult(**d) for d in result_dicts]
    count = loader.load_classifications(results)
    get_run_logger().info("Saved %d classification results", count)
    return count


# ─── Flow ─────────────────────────────────────────────────────────────────────

@flow(name="daily-ingest", log_prints=True)
def daily_ingest_flow(after_days: int = 7) -> dict:
    """End-to-end ingestion pipeline.

    1. Fetch bank emails from Gmail
    2. Parse → structured transactions
    3. Load raw transactions to DuckDB
    4. Classify unclassified transactions via LLM
    5. Persist classifications
    """
    db = DBManager()
    db.init_schema()

    emails = fetch_emails(after_days=after_days)
    transactions = parse_emails(emails)
    inserted = load_raw(transactions, db=db)
    result_dicts = classify_transactions(db=db)
    classified = load_classifications(result_dicts, db=db)
    events_assigned = assign_events(db=db)

    return {
        "emails_fetched": len(emails),
        "transactions_parsed": len(transactions),
        "raw_inserted": inserted,
        "classified": classified,
        "events_assigned": events_assigned,
    }


if __name__ == "__main__":
    result = daily_ingest_flow()
    print(result)
