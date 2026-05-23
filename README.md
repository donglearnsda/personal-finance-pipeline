# 💰 Personal Finance Pipeline

[![CI](https://github.com/donglearnsda/personal-finance-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/donglearnsda/personal-finance-pipeline/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11-blue)](https://www.python.org)
[![dbt](https://img.shields.io/badge/dbt-1.7-orange)](https://www.getdbt.com)
[![DuckDB](https://img.shields.io/badge/DuckDB-0.10-yellow)](https://duckdb.org)

A **personal finance data pipeline** that automatically ingests Vietnamese bank emails (Vietcombank + Timo), classifies transactions using the OpenAI API, and visualises spending patterns through an interactive Streamlit dashboard.

Built as a portfolio project to demonstrate **Analytics Engineering** skills: dbt modelling, data pipeline orchestration, LLM integration, and modern data stack tooling.

---

## 🤝 About this project

This project was built as a **vibe coding** exercise — the overall system design, product requirements, and domain logic (Vietnamese banking formats, spending buckets, financial goals) were defined by **Nguyen Van Dong** ([@donglearnsda](https://github.com/donglearnsda)). The implementation was carried out collaboratively with [Claude Code](https://claude.ai/claude-code) (Anthropic), which handled the bulk of code writing, debugging, and architecture decisions under the author's direction.

**Nguyen Van Dong's contributions:**
- Defined all product requirements, spending categories, and financial logic
- Provided real-world domain knowledge (VCB/Timo email formats, Vietnamese banking context)
- Made all architectural decisions (tech stack, schema design, budget rules)
- Reviewed and directed every implementation step
- Identified bugs, validated outputs, and iterated on features

This reflects how modern Analytics Engineers work: knowing *what* to build and *why*, then efficiently leveraging AI tooling to build it faster.

---

## 📐 Architecture

```mermaid
flowchart TD
    subgraph Ingestion ["📥 Ingestion (daily)"]
        Gmail["Gmail API\n(OAuth2 + Fernet encryption)"]
        VCB["VCB Parser\n(BeautifulSoup HTML)"]
        Timo["Timo Parser\n(Regex plain-text)"]
        LLM["OpenAI API\n(gpt-4o-mini · function_calling)"]
    end

    subgraph Storage ["🗄️ Storage (DuckDB)"]
        Raw[("raw_transactions")]
        Class[("transaction_classifications")]
        Budgets[("budgets\nplanned_events")]
    end

    subgraph Transform ["🔄 Transform (dbt)"]
        Stg["stg_transactions"]
        Fct["fct_transactions"]
        Summary["monthly_summary"]
        EF["emergency_fund_tracker"]
        Events["planned_events_tracker"]
    end

    subgraph Serve ["📊 Serve"]
        Dashboard["Streamlit\nlocalhost:8501"]
        Alerts["Alert Engine\n(4 rules)"]
        Telegram["Telegram Bot"]
    end

    Gmail --> VCB & Timo
    VCB & Timo --> Raw
    Raw --> LLM --> Class
    Raw & Class & Budgets --> Stg --> Fct
    Fct --> Summary & EF & Events
    Fct & Summary & EF & Events --> Dashboard
    Fct --> Alerts --> Telegram

    subgraph Orchestration
        Prefect["Prefect\n(daily + weekly flows)"]
    end
    Prefect -.->|schedules| Gmail
    Prefect -.->|triggers| Transform
    Prefect -.->|triggers| Alerts
```

---

## ✨ Features

- **Automated ingestion** — pulls bank notification emails from Gmail via OAuth2; supports Vietcombank (HTML receipts) and Timo Digital Bank (plain-text)
- **AI classification** — OpenAI gpt-4o-mini classifies each transaction into 8 spending buckets using `function_calling` for guaranteed structured output; low-confidence transactions flagged for manual review
- **Deterministic pre-classification** — known recurring accounts (gym, market vendor, securities broker) are matched from `account_map.csv` at confidence=1.0, skipping the LLM entirely
- **AI event assignment** — for event-based transactions (Traveling, Gift, Sport Event), the LLM also matches each transaction to a specific planned event by description
- **Internal transfer detection** — VCB→Timo salary top-ups automatically excluded from analysis
- **dbt-powered transforms** — staging + mart models with full test coverage
- **Two-level budgeting** — recurring monthly budgets for Fixed/Variable/Buffer/EF/Saving; named planned events for Traveling/Sport Event/Gift with automatic spending windows
- **Live alert engine** — 4 financial health rules evaluated weekly (emergency fund progress, buffer health, overspending, house purchase goal)
- **Interactive dashboard** — 3-page Streamlit app with Plotly charts, filters, and planned event progress cards
- **Telegram notifications** — weekly summary pushed to your phone
- **Secure by design** — Gmail credentials Fernet-encrypted at rest; all secrets gitignored; no real data committed

---

## 🛠️ Tech Stack

| Layer | Tool | Why |
|-------|------|-----|
| Database | [DuckDB](https://duckdb.org) | Columnar, embedded, zero-config — ideal for single-user analytics |
| Transformation | [dbt Core](https://www.getdbt.com) + dbt-duckdb | Industry-standard AE tooling; SQL-first, version-controlled models |
| Orchestration | [Prefect](https://prefect.io) | Python-native, modern Airflow alternative; built-in retries and logging |
| LLM | [OpenAI API](https://platform.openai.com) (gpt-4o-mini) | `function_calling` enforces structured JSON output; cost-effective at ~$0.0002/classification |
| Dashboard | [Streamlit](https://streamlit.io) + [Plotly](https://plotly.com) | Interactive multi-page app with zero frontend code |
| Email | Gmail API (OAuth2) | Direct inbox access; Fernet encryption for credentials |
| Containers | Docker + docker-compose | Reproducible local and cloud deployment |
| CI/CD | GitHub Actions | Auto-test on push; Docker build validation |
| Testing | pytest + pytest-cov | Unit + integration tests with coverage enforcement |

---

## 🚀 Quick Start

### Local (recommended for development)

```bash
# 1. Clone and create virtual environment
git clone https://github.com/donglearnsda/personal-finance-pipeline.git
cd personal-finance-pipeline
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 2. Install dependencies and initialise schema
make setup

# 3. Launch dashboard (uses sample data — no secrets needed)
make run
# → Open http://localhost:8501
```

### Docker

```bash
# Build image
make docker-build

# Copy and fill secrets
cp .env.example .env
# (edit .env — see Setup Guide below)

# Start dashboard + Prefect worker
make docker-run
# → Open http://localhost:8501

# Register scheduled flows (run once)
make docker-deploy
```

---

## ⚙️ Setup Guide

### Step 1 — Environment variables

```bash
cp .env.example .env
```

Fill in `.env` progressively — you only need the relevant section for each step:

| When | Variables to fill |
|------|-------------------|
| First run (dashboard) | None required — defaults work |
| Before `make ingest` | `OPENAI_API_KEY`, Gmail vars, `VCB_ACCOUNT_NUMBER`, `TIMO_ACCOUNT_NUMBER` |
| Telegram alerts | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` |
| Docker / Prefect Cloud | `PREFECT_API_KEY`, `PREFECT_API_URL` |

### Step 2 — Gmail API credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com) → Create project → Enable Gmail API
2. Create OAuth 2.0 credentials (Desktop app) → Download JSON
3. Place the file at `secrets/gmail_credentials.json`
4. Generate an encryption key:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
5. Add the key as `ENCRYPTION_KEY` in `.env`
6. Encrypt and remove the plain-text credentials:
   ```bash
   make encrypt-creds
   ```
   > On first `make ingest`, a browser window opens for the OAuth consent flow. The token is cached at `secrets/gmail_token.json`.

### Step 3 — OpenAI API key

1. Get an API key from [platform.openai.com](https://platform.openai.com/api-keys)
2. Add as `OPENAI_API_KEY` in `.env`

### Step 4 — Account map (optional but recommended)

Copy the sample and add your own recurring transfer accounts for deterministic classification (skips LLM):

```bash
cp data/account_map.sample.csv data/account_map.csv
# Edit data/account_map.csv — add your own account_number,name,description,bucket rows
```

> `data/account_map.csv` is gitignored — your real contact account numbers stay local.

### Step 5 — Run the pipeline

```bash
# Fetch and classify the last 7 days of emails
make ingest

# Refresh dbt models
make dbt-run

# Launch dashboard
make run
```

### Step 6 — Add planned events

For event-based buckets (Traveling, Sport Event, Gift), add planned events directly from the dashboard:
open the **Planned Events** section → click **➕ Add planned event**.

Or via SQL:

```sql
duckdb data/finance.duckdb

INSERT INTO planned_events (name, bucket, planned_month, target_amount, notes)
VALUES
    ('Đà Nẵng trip',       'Traveling',   '2026-08-01', 4500000, '2 nights hotel + flights'),
    ('HN Marathon 10K',    'Sport Event', '2026-09-01',  800000, 'race entry + gear'),
    ('Đám cưới bạn Minh',  'Gift',        '2026-07-01', 1400000, NULL);
```

---

## 📁 Project Structure

```
personal-finance-pipeline/
├── src/
│   ├── ingestion/
│   │   ├── parsers/
│   │   │   ├── base_parser.py       # RawTransaction model + BaseParser ABC
│   │   │   ├── vcb_parser.py        # BeautifulSoup HTML parser for VCB receipts
│   │   │   └── timo_parser.py       # Regex parser for Timo plain-text emails
│   │   ├── gmail_client.py          # OAuth2 Gmail API wrapper
│   │   ├── classifier.py            # OpenAI function_calling → bucket + confidence
│   │   └── loader.py                # DuckDB insert with Python-level dedup
│   ├── alerts/
│   │   ├── rules.py                 # 4 financial health rules
│   │   └── telegram_notifier.py     # Telegram bot alerts
│   ├── flows/
│   │   ├── daily_ingest.py          # Prefect: fetch → parse → classify → load → assign events
│   │   └── weekly_transform.py      # Prefect: dbt run → alerts → Telegram
│   └── utils/
│       ├── db.py                    # DuckDB singleton + schema init
│       └── secrets.py               # Fernet encrypt/decrypt for Gmail creds
│
├── dbt_project/
│   ├── models/
│   │   ├── staging/
│   │   │   ├── sources.yml          # raw_transactions, classifications, budgets, planned_events
│   │   │   ├── stg_transactions.sql # Join raw + LLM classifications; exclude internals
│   │   │   └── schema.yml
│   │   └── marts/
│   │       ├── fct_transactions.sql          # Fact table with budget context
│   │       ├── monthly_summary.sql           # Budget vs actual by month + bucket
│   │       ├── emergency_fund_tracker.sql     # Running EF total + projected completion
│   │       ├── planned_events_tracker.sql     # Event target vs actual (AI-first + window fallback)
│   │       └── schema.yml
│   ├── tests/
│   │   └── assert_positive_amounts.sql
│   ├── dbt_project.yml
│   └── profiles.yml
│
├── webapp/
│   ├── app.py                       # Entry point + shared DB session state
│   ├── pages/
│   │   ├── 1_Dashboard.py           # KPIs, budget vs actual, EF trend, planned events
│   │   ├── 2_Transactions.py        # Filterable table + CSV export
│   │   └── 3_Analysis.py            # Spending trends by day/month
│   └── components/
│       ├── charts.py                # Plotly chart builders
│       └── filters.py               # Reusable sidebar filter widgets
│
├── tests/
│   ├── conftest.py                  # session + function-scoped in-memory DuckDB fixtures
│   ├── unit/
│   │   ├── test_parsers.py          # VCB + Timo parser tests
│   │   ├── test_classifier.py       # Mocked OpenAI API tests
│   │   ├── test_db.py               # Schema + query helpers
│   │   ├── test_loader.py           # Insert, dedup, classification upsert
│   │   └── test_alert_rules.py      # All 4 alert rules
│   ├── integration/
│   │   └── test_pipeline.py         # Parser → loader → DuckDB round-trip
│   └── data_quality/
│       └── expectations.json        # Great Expectations suite
│
├── docker/
│   ├── Dockerfile                   # Multi-stage Python 3.11 build
│   ├── docker-compose.yml           # app + worker services
│   └── deploy_flows.py              # Register Prefect deployments
│
├── .github/workflows/
│   ├── ci.yml                       # lint → pytest → dbt compile → bandit
│   └── docker-build.yml             # Build + optional push to GHCR
│
├── data/
│   ├── sample_transactions.csv      # Demo data (no real amounts)
│   ├── account_map.sample.csv       # Template for deterministic account classification
│   └── .gitkeep
├── secrets/                         # gitignored — Gmail credentials live here
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── Makefile
```

---

## 🗄️ Database Schema

```
raw_transactions                    transaction_classifications
────────────────────────────        ──────────────────────────────
id (PK)                             transaction_id (PK, FK)
date                                bucket
amount            ──────────►       confidence
description                         reasoning
account                             needs_review
email_id (UNIQUE)                   event_id (FK → planned_events)
raw_text                            classified_at
is_internal
credit_account

budgets                   planned_events
───────                   ──────────────────────────
month (PK)                id (PK)
bucket (PK)               name
amount                    bucket
                          planned_month
                          spending_start_date (optional override)
                          target_amount
                          status
                          notes

checkpoints
───────────
id (PK)
checkpoint_type
target_date
condition
status
checked_at
```

**Design decisions:**
- `transaction_classifications` is separate from `raw_transactions` — enables re-classification after prompt tuning without touching the source-of-truth
- `event_id` on `transaction_classifications` — LLM explicitly links Traveling/Gift/Sport Event transactions to a specific planned event; window-based fallback used when NULL
- `planned_events` separates event-driven budgets from recurring monthly budgets — actual spend computed live from transactions
- `is_internal = TRUE` on own-account transfers (VCB→Timo top-ups) — excluded from all analysis at the source layer

---

## 📸 Screenshots

### Dashboard
![Dashboard — KPIs and Budget vs Actual](docs/screenshots/webapp_dashboard_sreenshot1.png)
*KPI row (Emergency Fund, Saving, Buffer) · Budget vs Actual for recurring buckets*

![Dashboard — Planned Events and Saving Progress](docs/screenshots/webapp_dashboard_sreenshot2.png)
*Planned event progress cards with spending window · Saving gauge*

### Transactions
![Transactions page](docs/screenshots/webapp_transaction_screenshot.png)
*Filterable transaction table with bucket/account filters · Spending by bucket summary · CSV export*

### Analysis
![Analysis page](docs/screenshots/webapp_analysis_screenshot.png)
*Financial Health Alerts (4 rules) · Daily Spending by Bucket stacked bar*

---

## 📊 dbt Models

| Model | Type | Description |
|-------|------|-------------|
| `stg_transactions` | View | Raw + LLM join; `is_internal` filtered out |
| `fct_transactions` | Table | Fact table with `monthly_budget` and `pct_of_budget` per transaction |
| `monthly_summary` | Table | Budget vs actual by month × bucket; `ok`/`warning`/`over` status |
| `emergency_fund_tracker` | Table | Running EF total, expected trajectory, projected completion date |
| `planned_events_tracker` | Table | Named events with live `actual_amount` — AI-first event matching with automatic window fallback |

### Lineage Graph
![dbt lineage graph](docs/screenshots/dbt_screenshot_lineage_graph.png)
*Raw sources → `stg_transactions` → `fct_transactions` → mart models*

### Model Detail (dbt docs)
![planned_events_tracker model](docs/screenshots/dbt_screenshot_planned_events_tracker_mart.png)
*`planned_events_tracker` columns, types, and description as shown in dbt docs*

Run `make dbt-docs` to browse the full interactive lineage graph locally.

---

## 🚨 Alert Rules

Evaluated every Monday by the `weekly-transform` Prefect flow:

| Rule | Trigger | Severity |
|------|---------|---------|
| Emergency Fund progress | Behind monthly 2.5M/month schedule | 🔴 Red if > 1 month behind |
| Buffer health | Monthly buffer < 30% remaining | 🔴 Red / 🟡 Yellow |
| Bucket overspending | Any bucket > 120% of monthly budget | 🔴 Red |
| House purchase rule | Saving ≥ 200M **AND** Emergency Fund ≥ 50M | 🟢 Green when met |

---

## 🧪 Testing

```bash
# Run all tests
make test

# With coverage report
make test-cov

# Lint
make lint

# Security scan
make security
```

---

## 🔐 Security

| Concern | Mitigation |
|---------|------------|
| Real transaction data | `data/*.duckdb` in `.gitignore`; only `sample_transactions.csv` (fake data) committed |
| Gmail OAuth credentials | Fernet-encrypted at `secrets/*.enc`; plain-text file deleted after encryption |
| API keys | `.env` gitignored; `.env.example` committed with placeholder values only |
| Bank account numbers | Never hardcoded; loaded from `.env` only; `.env.example` uses placeholder values |
| Contact account numbers | `data/account_map.csv` gitignored; `account_map.sample.csv` committed with anonymized data |
| Container secrets | `secrets/` mounted read-only; never baked into image |
| Code scanning | bandit runs in CI on every push |

---

## 🗺️ Roadmap

- [ ] Manual review UI — Streamlit form to correct low-confidence classifications
- [ ] Multi-month budget propagation — auto-copy previous month's budget to new months
- [ ] Export to Google Sheets — monthly summary sync
- [ ] Mobile-friendly dashboard — responsive layout

---

## 📄 License

MIT — free to use, fork, and adapt for your own finances.

---

*Built by [Nguyen Van Dong](https://github.com/donglearnsda) with [Claude Code](https://claude.ai/claude-code) · Stack: DuckDB · dbt · Prefect · Streamlit · OpenAI API*
