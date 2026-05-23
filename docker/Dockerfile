# ─── Stage 1: builder ─────────────────────────────────────────────────────────
# Installs all Python dependencies into /install so the runtime image
# only copies the compiled packages — no build tools needed at runtime.
FROM python:3.11-slim AS builder

WORKDIR /build

# System libs required by duckdb (C++ ABI), lxml, and cryptography
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc g++ libffi-dev libssl-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ─── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

LABEL maintainer="Nguyen Van Dong"
LABEL description="Personal Finance Pipeline — Streamlit dashboard + Prefect worker"

# Minimal runtime system libs (lxml needs libxml2)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libxml2 libssl3 curl \
    && rm -rf /var/lib/apt/lists/*

# Non-root user — principle of least privilege
RUN useradd -m -u 1000 -s /bin/bash appuser

WORKDIR /app

# Copy compiled packages from builder
COPY --from=builder /install /usr/local

# Copy application source (secrets/ and data/ are bind-mounted at runtime)
COPY --chown=appuser:appuser src/           ./src/
COPY --chown=appuser:appuser webapp/        ./webapp/
COPY --chown=appuser:appuser dbt_project/   ./dbt_project/
COPY --chown=appuser:appuser data/sample_transactions.csv ./data/sample_transactions.csv

# Ensure runtime directories exist with correct ownership
RUN mkdir -p data secrets && chown appuser:appuser data secrets

USER appuser

# Streamlit config: disable telemetry, run headless
ENV STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_HEADLESS=true \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "webapp/app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0"]
