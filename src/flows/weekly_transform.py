"""Prefect flow: run dbt transformations + evaluate alert rules."""

from __future__ import annotations

import asyncio
import logging
import subprocess
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from prefect import flow, get_run_logger, task

from src.alerts.rules import AlertEngine
from src.alerts.telegram_notifier import TelegramNotifier

load_dotenv()

_DBT_DIR = Path("dbt_project")


# ─── Tasks ────────────────────────────────────────────────────────────────────

@task(name="dbt-run", retries=1)
def run_dbt_models() -> dict:
    """Execute dbt run to refresh all staging and mart models."""
    logger = get_run_logger()
    logger.info("Running dbt models…")

    result = subprocess.run(
        ["dbt", "run", "--profiles-dir", str(_DBT_DIR)],
        cwd=str(_DBT_DIR),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error("dbt run failed:\n%s", result.stderr)
        raise RuntimeError(f"dbt run failed: {result.stderr[:500]}")

    logger.info("dbt run completed:\n%s", result.stdout[-500:])
    return {"status": "ok", "stdout": result.stdout[-500:]}


@task(name="dbt-test")
def run_dbt_tests() -> dict:
    """Execute dbt test to validate model output."""
    logger = get_run_logger()
    result = subprocess.run(
        ["dbt", "test", "--profiles-dir", str(_DBT_DIR)],
        cwd=str(_DBT_DIR),
        capture_output=True,
        text=True,
    )
    passed = result.returncode == 0
    if not passed:
        logger.warning("Some dbt tests failed:\n%s", result.stdout[-500:])
    return {"passed": passed, "output": result.stdout[-500:]}


@task(name="evaluate-alerts")
def evaluate_alerts() -> list[dict]:
    """Run all financial alert rules and return serialisable alert list."""
    logger = get_run_logger()
    engine = AlertEngine()
    alerts = engine.run_all_checks(reference_month=date.today().replace(day=1))

    red_count = sum(1 for a in alerts if a.severity == "red")
    logger.info("Alert check complete: %d alerts (%d red)", len(alerts), red_count)
    return [{"rule": a.rule, "severity": a.severity, "message": a.message, "detail": a.detail} for a in alerts]


@task(name="send-telegram-summary")
def send_telegram_summary(alert_dicts: list[dict]) -> None:
    """Send daily summary via Telegram bot."""
    from src.alerts.rules import Alert

    logger = get_run_logger()
    try:
        notifier = TelegramNotifier()
        alerts = [Alert(**d) for d in alert_dicts]
        asyncio.run(notifier.send_daily_summary(alerts))
        logger.info("Telegram summary sent")
    except EnvironmentError as exc:
        logger.warning("Telegram not configured, skipping: %s", exc)
    except Exception:
        logger.exception("Failed to send Telegram summary")


# ─── Flow ─────────────────────────────────────────────────────────────────────

@flow(name="weekly-transform", log_prints=True)
def weekly_transform_flow(send_alerts: bool = True) -> dict:
    """Weekly dbt transformation + alert evaluation pipeline.

    1. Run dbt models to refresh aggregated tables
    2. Run dbt tests
    3. Evaluate alert rules
    4. Send Telegram summary (if configured)
    """
    dbt_result = run_dbt_models()
    test_result = run_dbt_tests()
    alert_dicts = evaluate_alerts()

    if send_alerts:
        send_telegram_summary(alert_dicts)

    return {
        "dbt_run": dbt_result["status"],
        "dbt_tests_passed": test_result["passed"],
        "alerts": len(alert_dicts),
        "red_alerts": sum(1 for a in alert_dicts if a["severity"] == "red"),
    }


if __name__ == "__main__":
    result = weekly_transform_flow()
    print(result)
