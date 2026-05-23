.PHONY: help setup install run test test-cov lint \
        dbt-run dbt-test dbt-docs \
        docker-build docker-run docker-stop \
        encrypt-creds init-db clean

# ─── Defaults ────────────────────────────────────────────────────────────────
PYTHON     := python
DBT_DIR    := dbt_project
WEBAPP_DIR := webapp

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

# ─── Setup ───────────────────────────────────────────────────────────────────
setup: install init-db ## Full first-time setup
	@echo "✅ Setup complete. Copy .env.example → .env and fill in your secrets."

install: ## Install Python dependencies
	pip install -r requirements.txt

init-db: ## Initialise DuckDB schema
	$(PYTHON) -c "from src.utils.db import DBManager; DBManager().init_schema()"

encrypt-creds: ## Encrypt Gmail credentials (run after placing gmail_credentials.json in secrets/)
	$(PYTHON) -c "from src.utils.secrets import SecretsManager; SecretsManager().encrypt_credentials()"

# ─── Run ─────────────────────────────────────────────────────────────────────
run: ## Start the Streamlit dashboard
	streamlit run $(WEBAPP_DIR)/app.py --server.port 8501

ingest: ## Trigger a manual ingestion run (Prefect flow)
	$(PYTHON) -m src.flows.daily_ingest

transform: ## Run dbt models + weekly alerts
	$(PYTHON) -m src.flows.weekly_transform

# ─── dbt ─────────────────────────────────────────────────────────────────────
dbt-run: ## Run all dbt models
	DUCKDB_PATH=$(CURDIR)/data/finance.duckdb dbt run --profiles-dir $(DBT_DIR) --project-dir $(DBT_DIR)

dbt-test: ## Run dbt tests
	DUCKDB_PATH=$(CURDIR)/data/finance.duckdb dbt test --profiles-dir $(DBT_DIR) --project-dir $(DBT_DIR)

dbt-docs: ## Generate and serve dbt docs
	DUCKDB_PATH=$(CURDIR)/data/finance.duckdb dbt docs generate --profiles-dir $(DBT_DIR) --project-dir $(DBT_DIR) && \
	dbt docs serve --profiles-dir $(DBT_DIR) --project-dir $(DBT_DIR)

# ─── Testing ─────────────────────────────────────────────────────────────────
test: ## Run pytest
	pytest tests/ -v

test-cov: ## Run pytest with coverage report (fails if < 80%)
	pytest tests/unit tests/integration -v --cov=src --cov-report=term-missing --cov-report=html --cov-fail-under=80

lint: ## Run ruff linter
	ruff check src/ tests/

lint-fix: ## Auto-fix ruff lint issues
	ruff check src/ tests/ --fix

security: ## Run bandit security scan
	bandit -r src/ -ll

# ─── Docker ──────────────────────────────────────────────────────────────────
docker-build: ## Build Docker image (no cache)
	docker compose -f docker/docker-compose.yml build --no-cache

docker-run: ## Start app + worker (detached)
	docker compose -f docker/docker-compose.yml up -d app worker

docker-stop: ## Stop all Docker services
	docker compose -f docker/docker-compose.yml down

docker-logs: ## Tail Docker logs for all services
	docker compose -f docker/docker-compose.yml logs -f

docker-app-logs: ## Tail Streamlit app logs only
	docker compose -f docker/docker-compose.yml logs -f app

docker-shell: ## Open a shell in the app container
	docker compose -f docker/docker-compose.yml exec app bash

docker-deploy: ## Register Prefect flow deployments (run once after worker is up)
	docker compose -f docker/docker-compose.yml run --rm deploy

# ─── Cleanup ─────────────────────────────────────────────────────────────────
clean: ## Remove build artifacts
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	rm -rf .pytest_cache htmlcov .coverage
	rm -rf $(DBT_DIR)/target $(DBT_DIR)/dbt_packages
