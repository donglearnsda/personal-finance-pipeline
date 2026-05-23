"""Register both Prefect flows as deployments with schedules.

Run once after the worker is started:
    docker compose run --rm deploy
or locally:
    python docker/deploy_flows.py
"""

from __future__ import annotations

from prefect import flow
from prefect.deployments import Deployment
from prefect.server.schemas.schedules import CronSchedule

from src.flows.daily_ingest import daily_ingest_flow
from src.flows.weekly_transform import weekly_transform_flow


def deploy() -> None:
    # Daily ingest — runs every day at 07:00 Vietnam time (UTC+7 = 00:00 UTC)
    daily_dep = Deployment.build_from_flow(
        flow=daily_ingest_flow,
        name="daily-ingest-prod",
        work_pool_name="personal-finance-pool",
        schedule=CronSchedule(cron="0 0 * * *", timezone="Asia/Ho_Chi_Minh"),
        parameters={"after_days": 2},
        description="Fetch VCB + Timo bank emails, parse, classify, load to DuckDB",
        tags=["production", "ingest"],
    )
    daily_dep.apply()
    print("✅ Deployed: daily-ingest-prod  (every day 07:00 ICT)")

    # Weekly transform — runs every Monday at 07:30 Vietnam time
    weekly_dep = Deployment.build_from_flow(
        flow=weekly_transform_flow,
        name="weekly-transform-prod",
        work_pool_name="personal-finance-pool",
        schedule=CronSchedule(cron="30 0 * * 1", timezone="Asia/Ho_Chi_Minh"),
        parameters={"send_alerts": True},
        description="Run dbt models, evaluate alert rules, send Telegram summary",
        tags=["production", "transform"],
    )
    weekly_dep.apply()
    print("✅ Deployed: weekly-transform-prod  (every Monday 07:30 ICT)")


if __name__ == "__main__":
    deploy()
