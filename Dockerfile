# syntax=docker/dockerfile:1

# Trois images depuis ce fichier (ADR-0005 : une appli Coolify « Dockerfile » chacune) :
#   docker build --target api   -t ia-cloud-api .     API, cible par défaut
#   docker build --target train -t ia-cloud-train .   entraînement, lancé à la demande
#   docker build --target orchestrator -t ia-cloud-orchestrator .   code server Dagster (réentraînement)
#   docker build --target ingest -t ia-cloud-ingest .   consumer Redpanda erp.orders -> DuckLake
#   docker build --target ui     -t ia-cloud-ui .       IHM publique, client de l'API

# Image de base figée par version et par empreinte : un build donne toujours le même
# système. À mettre à jour volontairement pour récupérer les correctifs de sécurité.
ARG PYTHON_IMAGE=python:3.12.15-slim-trixie@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704


# ── Base commune : correctifs de sécurité OS pas encore dans l'image figée ──
# Partagée par toutes les cibles pour que les images API et Dagster soient scannées propres.
# shortcut: seuls apt, zlib1g, openssl et libzstd1 sont mis à niveau (CVE signalées par Trivy) ; ajouter un paquet
# ici quand Trivy en signale un nouveau, ou bumper le digest de PYTHON_IMAGE quand il les corrige.
FROM ${PYTHON_IMAGE} AS base

RUN apt-get update \
    && apt-get install -y --only-upgrade apt zlib1g libc6 libc-bin libssl3t64 openssl openssl-provider-legacy libzstd1 \
    && rm -rf /var/lib/apt/lists/*

# OpenTelemetry vers Traceway (ADR-0008 à 0010), éteint par défaut : en production, Coolify
# fixe OTEL_SDK_DISABLED=false et OTEL_EXPORTER_OTLP_HEADERS=Authorization=Bearer <jeton>.
# Pas de métriques HTTP automatiques : Traceway calcule latence et débit à partir des traces.
# Routes /health* (healthchecks Docker et Coolify) non tracées : bruit dans les endpoints et la latence.
ENV OTEL_SDK_DISABLED=true \
    OTEL_EXPORTER_OTLP_ENDPOINT=http://traceway/api/otel \
    OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
    OTEL_TRACES_EXPORTER=otlp \
    OTEL_LOGS_EXPORTER=otlp \
    OTEL_METRICS_EXPORTER=none \
    OTEL_PYTHON_LOG_CORRELATION=true \
    OTEL_PYTHON_LOG_LEVEL=info \
    OTEL_PYTHON_FASTAPI_EXCLUDED_URLS=/health


# ── Dépendances de l'API et package, installés dans /app/.venv (sans mlflow) ──
# Les suites de tests livrées avec scipy, pandas, sklearn... sont retirées : ~100 Mo.
FROM base AS builder

COPY --from=ghcr.io/astral-sh/uv:0.7.7 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Dépendances seules d'abord : cette couche reste en cache tant que uv.lock ne change pas.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-default-groups --no-install-project

COPY pyproject.toml uv.lock main.py ./
COPY src/ src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-editable \
    && find /app/.venv -type d -name tests -prune -exec rm -rf {} +


# ── Entraînement : dépendances de l'API + mlflow ──
# L'utilisateur app peut créer ses sorties dans /app (artifacts/, mlruns/, mlflow.db),
# mais pas modifier le .venv ni les sources, qui restent à root.
FROM builder AS train

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group train --no-editable \
    && find /app/.venv -type d -name tests -prune -exec rm -rf {} + \
    && useradd --create-home --uid 1000 app \
    && mkdir /app/artifacts \
    && chown app:app /app /app/artifacts

# Pas de Git dans l'image : mlflow ne cherche pas le commit du code.
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    GIT_PYTHON_REFRESH=quiet

USER 1000:1000

CMD ["python", "main.py", "train"]


# ── Modèle : entraîné au build tant qu'il n'est pas lu sur S3 (ADR-0002) ──
FROM train AS model

RUN python main.py train


# ── Réentraînement planifié : code server Dagster (gRPC :4000) pour le dagster-workspace du VPS ──
# Les runs s'exécutent ici (DefaultRunLauncher) : mêmes dépendances que l'entraînement + dagster.
FROM train AS orchestrator

USER root

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group train --group orchestration --no-editable \
    && find /app/.venv -type d -name tests -prune -exec rm -rf {} + \
    && install -d -o app -g app /app/dagster_home

COPY dagster.yaml /app/dagster_home/dagster.yaml

ENV DAGSTER_HOME=/app/dagster_home

USER 1000:1000

EXPOSE 4000

# Version de l'image dans les traces (comparaison entre versions dans Traceway).
ARG APP_VERSION=dev
# Métriques ML (ADR-0011) : seul ce service en envoie, en jauges.
ENV OTEL_SERVICE_NAME=ia-cloud-dagster \
    OTEL_RESOURCE_ATTRIBUTES=service.version=${APP_VERSION} \
    OTEL_METRICS_EXPORTER=otlp

CMD ["opentelemetry-instrument", "dagster", "api", "grpc", "-h", "0.0.0.0", "-p", "4000", "-m", "express_delivery.orchestration.definitions"]


# ── Consumer ERP : topic erp.orders -> DuckLake, dépendances de l'API + confluent-kafka ──
FROM builder AS ingest-deps

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group streaming --no-editable \
    && find /app/.venv -type d -name tests -prune -exec rm -rf {} +


FROM base AS ingest

RUN python -m pip uninstall --yes pip \
    && useradd --create-home --uid 1000 app

WORKDIR /app

COPY --from=ingest-deps /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 1000:1000

# Extensions DuckDB installées au build, comme pour l'API.
RUN python -c "import duckdb; duckdb.sql('INSTALL ducklake; INSTALL postgres; INSTALL httpfs')"

# Version de l'image dans les traces (comparaison entre versions dans Traceway).
ARG APP_VERSION=dev
ENV OTEL_SERVICE_NAME=ia-cloud-erp-ingest \
    OTEL_RESOURCE_ATTRIBUTES=service.version=${APP_VERSION}

CMD ["opentelemetry-instrument", "python", "-m", "express_delivery.infrastructure.redpanda.erp_orders_consumer"]


# ── IHM publique : simple client de l'API, FastAPI et uvicorn seuls (versions de uv.lock) ──
# Ni modèle, ni pandas, ni DuckDB : l'IHM ne parle qu'à l'API (variables API_URL et API_KEY).
FROM base AS ui-deps

COPY --from=ghcr.io/astral-sh/uv:0.7.7 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv export --locked --no-default-groups --no-emit-project --no-hashes -o /tmp/lock.txt \
    && uv venv /app/.venv \
    && uv pip install --python /app/.venv/bin/python --constraint /tmp/lock.txt fastapi uvicorn \
       opentelemetry-distro opentelemetry-exporter-otlp-proto-http \
       opentelemetry-instrumentation-fastapi opentelemetry-instrumentation-urllib \
       opentelemetry-instrumentation-logging


FROM base AS ui

RUN python -m pip uninstall --yes pip \
    && useradd --create-home --uid 1000 app

WORKDIR /app

COPY --from=ui-deps /app/.venv /app/.venv
COPY src/express_delivery/__init__.py src/express_delivery/
COPY src/express_delivery/ui/ src/express_delivery/ui/

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 1000:1000

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

# Version de l'image dans les traces (comparaison entre versions dans Traceway).
ARG APP_VERSION=dev
ENV OTEL_SERVICE_NAME=ia-cloud-ui \
    OTEL_RESOURCE_ATTRIBUTES=service.version=${APP_VERSION}

CMD ["opentelemetry-instrument", "uvicorn", "--factory", "express_delivery.ui.app:from_env", "--host", "0.0.0.0", "--port", "8000"]


# ── API : sans uv, sans mlflow, sans pip, sans sources ni traces MLflow ──
FROM base AS api

# pip ne sert pas à l'exécution et porte la plupart des vulnérabilités de l'image de base.
RUN python -m pip uninstall --yes pip \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /app/data \
    && chown app:app /app/data

WORKDIR /app

# Code, dépendances et modèle appartiennent à root : l'API ne peut pas les modifier.
COPY --from=builder /app/.venv /app/.venv
COPY --from=model /app/artifacts /app/artifacts

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Sans droits root (ADR-0006). UID numérique : vérifiable sans lire /etc/passwd.
USER 1000:1000

# Extensions DuckDB installées au build : l'API n'a pas à les télécharger au démarrage.
RUN python -c "import duckdb; duckdb.sql('INSTALL ducklake; INSTALL postgres; INSTALL httpfs')"

EXPOSE 8000

# Healthcheck utilisé par Coolify pour le rolling update (ADR-0005) : échoue tant que
# /health/ready ne répond pas 200.
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)"]

# Version de l'image dans les traces (comparaison entre versions dans Traceway).
ARG APP_VERSION=dev
ENV OTEL_SERVICE_NAME=ia-cloud-api \
    OTEL_RESOURCE_ATTRIBUTES=service.version=${APP_VERSION}

CMD ["opentelemetry-instrument", "uvicorn", "express_delivery.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
