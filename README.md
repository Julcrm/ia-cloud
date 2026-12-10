# Éligibilité à la livraison express

> Prédire si une commande peut être livrée dans la journée.

**Stack** : Python 3.12 · uv · scikit-learn · MLflow · FastAPI · DuckDB / DuckLake · Redpanda · Dagster · OpenTelemetry (Traceway) · Coolify

## Architecture

### Flux des données et du modèle

```mermaid
flowchart LR
    sim["Simulateur ERP<br/>historique + démos"]
    topic[("Redpanda<br/>topic erp.orders")]
    erpdb[("PostgreSQL<br/>base ERP")]
    lake[("DuckLake<br/>catalogue PostgreSQL<br/>Parquet sur Garage")]
    models[("Garage S3<br/>models/ + current.json")]
    dagster["Dagster<br/>retrain_model 3 h<br/>monitor_model 3 h 30<br/>purge_erp_orders 4 h"]
    api["API FastAPI<br/>/v1/predictions<br/>/v1/erp-orders"]
    ui["IHM publique"]
    traceway["Traceway<br/>traces, logs,<br/>métriques ML"]

    sim -->|commandes JSON| topic
    topic -->|erp-postgres-sink| erpdb
    topic -->|erp-ducklake-sink| lake
    lake -->|entraînement, suivi| dagster
    dagster -->|modèle publié si F1 ≥ modèle en service| models
    models -->|rechargement à chaud| api
    lake -->|dernières commandes| api
    ui -->|API_KEY| api
    ui -->|bouton démo| sim
    api & ui & dagster -. OpenTelemetry .-> traceway
```

La cible est simulée par la règle métier (ADR-0007) : l'entraînement la recalcule sur les
commandes de DuckLake, et `monitor_model` mesure chaque nuit le F1 et la dérive (PSI) du
modèle en service sur les commandes des dernières 24 h (ADR-0011).

### Intégration et déploiement continus (GitHub Actions)

```mermaid
flowchart LR
    feat["feature/*"] -->|pull request| dev["dev"]
    bot["Dependabot<br/>uv, actions, Docker<br/>chaque semaine"] -->|pull request| dev
    dev -->|pull request de release| main["main"]

    subgraph ci["Workflow CI (pull request et push sur dev, main)"]
        tests["Lint, tests et contrat<br/>ruff, pytest, openapi.yml"]
        docker["Images Docker<br/>build api, orchestrator, ingest, ui<br/>démarrage durci, Trivy"]
        publish["Publication GHCR<br/>tags branche, sha-commit, latest"]
        deploy["Déploiement Coolify<br/>via Tailscale (OIDC)"]
        tests --> docker
        docker -->|push seulement| publish
        publish -->|push sur main seulement| deploy
    end

    dev & main -.-> tests
    deploy -->|"rolling update, tag sha-commit"| apps["ia-cloud-api, delivery-ui,<br/>ia-cloud-jobs"]
```

Une pull request ne fait que tester et construire les images ; un push sur `dev` les publie
aussi ; seul un push sur `main` (fusion d'une release) déploie. Les actions sont figées par
SHA de commit.

### Services dans Coolify (VPS)

```mermaid
flowchart TB
    gh["GitHub Actions<br/>tests, Trivy, images GHCR"]

    subgraph projet["Apps du projet"]
        apiapp["ia-cloud-api<br/>Docker Image, rolling update"]
        uiapp["delivery-ui<br/>Docker Image, exposée sur Internet"]
        subgraph jobs["ia-cloud-jobs (compose)"]
            dag["ia-cloud-dagster<br/>code server gRPC :4000"]
            dlsink["erp-ducklake-sink"]
        end
        subgraph erp["erp (compose)"]
            simu["erp-simulator"]
            pgsink["erp-postgres-sink"]
        end
    end

    subgraph partages["Services partagés du VPS"]
        pg[("PostgreSQL")]
        garage[("Garage S3")]
        rp[("Redpanda")]
        dws["dagster-workspace<br/>webserver + daemon"]
        tw["Traceway"]
    end

    gh -->|"Tailscale : deploy, tag sha-commit"| apiapp & jobs
    gh -->|deploy| uiapp
    dws -->|gRPC| dag
    uiapp --> apiapp
    uiapp --> simu
    simu --> rp
    rp --> dlsink & pgsink
    pgsink --> pg
    dlsink & dag & apiapp --> pg & garage
    apiapp & uiapp & jobs -. OTLP .-> tw
```

Chaque push sur `main` publie les images `sha-<commit>` et redéploie les apps (ADR-0005) ;
l'API seule est une app « Docker Image », le seul type où Coolify fait un rolling update
piloté par `/health/ready`. En local, le catalogue DuckLake et les fichiers Parquet restent
dans `data/`.

---

## Démarrage rapide

Prérequis : [uv](https://docs.astral.sh/uv/). Il installe lui-même la bonne
version de Python.

```bash
uv sync                    # crée .venv et installe les dépendances et le package
uv run main.py train       # entraîne le modèle et l'enregistre dans artifacts/
API_KEY=dev uv run uvicorn express_delivery.api.app:app --reload
```

L'API est alors disponible sur <http://localhost:8000>, et sa documentation
interactive sur <http://localhost:8000/docs>.

## Commandes

| Commande | Rôle |
|----------|------|
| `uv run main.py train` | Entraîne le modèle, suit l'entraînement dans MLflow, sauvegarde les artefacts |
| `uv run main.py predict-batch` | Charge le modèle, prédit un lot de commandes, écrit le CSV |
| `API_KEY=... uv run uvicorn express_delivery.api.app:app` | Démarre l'API |
| `uv run pytest` | Lance les tests de prédiction, de l'API et de conformité au contrat |
| `uv run ruff check .` | Vérifie le code (erreurs, imports, syntaxe) |
| `uv run ruff format .` | Formate le code |
| `docker build --target api -t ia-cloud-api .` | Construit l'image de l'API, sans mlflow (modèle entraîné pendant le build) |
| `docker build --target train -t ia-cloud-train .` | Construit l'image d'entraînement, avec mlflow |
| `docker run -e API_KEY=... -p 8000:8000 ia-cloud-api` | Lance l'API en conteneur |
| `docker run --rm ia-cloud-train` | Entraîne le modèle ; le conteneur s'arrête à la fin |
| `uv run mlflow ui` | Ouvre l'interface MLflow sur <http://localhost:5000> |

### Artefacts produits

```text
artifacts/
├── express_delivery_model.joblib   # pipeline scikit-learn entraîné
├── features.json                   # variables attendues par le modèle
├── metrics.json                    # métriques sur le jeu de test
├── model_card.json                 # résumé du modèle (cellule 55), servi par GET /v1/model
└── batch_predictions.csv           # sortie de predict-batch
```

## Images publiées

Le pipeline publie quatre images sur le registre GitHub (GHCR) après chaque fusion,
jamais sur une pull request, et seulement si les tests, le démarrage et l'analyse de
vulnérabilités sont au vert.

| Image | Rôle |
|-------|------|
| `ghcr.io/julcrm/ia-cloud-api` | API FastAPI (modèle lu sur Garage en production) |
| `ghcr.io/julcrm/ia-cloud-orchestrator` | Code server Dagster (réentraînement, suivi du modèle, rétention) |
| `ghcr.io/julcrm/ia-cloud-ingest` | Consumer `erp.orders` → DuckLake |
| `ghcr.io/julcrm/ia-cloud-ui` | IHM publique |

Tags : `dev` et `sha-<commit>` après une fusion dans `dev` ; `main`, `latest` et
`sha-<commit>` après une fusion dans `main`.

```bash
docker pull ghcr.io/julcrm/ia-cloud-api:latest
```

## API

Le contrat est [`openapi.yml`](openapi.yml) : il est fourni et ne se modifie pas. La
documentation générée (`/docs`, `/openapi.json`) doit décrire la même API. Chaque
opération y indique sa séance (`x-session`) ; celles des séances suivantes ne sont pas
encore implémentées : `POST /v1/predictions/batch`, `GET /v1/predictions/{order_id}`
(séance 5) et `GET /metrics` (séance 7).

| Méthode | Route | Description |
|---------|-------|-------------|
| `GET` | `/health` | Sonde de vivacité : répond 200 tant que le processus tourne |
| `GET` | `/health/ready` | Sonde de disponibilité : vérifie le modèle, le stockage et la clé d'API, sinon 503 |
| `POST` | `/v1/orders` | Enregistre une commande (202) ; la prédiction est calculée en tâche de fond |
| `GET` | `/v1/orders/{order_id}` | Relit une commande enregistrée |
| `POST` | `/v1/predictions` | Prédiction synchrone pour une commande |
| `GET` | `/v1/model` | Model card du modèle en service : version, date d'entraînement, variables, métriques (503 sans modèle) |

Les routes `/v1/*` exigent l'en-tête `X-API-Key` (401 sinon) ; les sondes `/health`
restent ouvertes. Sans variable `API_KEY`, les routes `/v1/*` sont refusées et
`/health/ready` répond 503.

```bash
curl -H "X-API-Key: dev" http://localhost:8000/v1/model

curl -X POST http://localhost:8000/v1/predictions \
  -H "X-API-Key: dev" -H "Content-Type: application/json" \
  -d '{"hour": 14, "day_of_week": 2, "weekend": 0, "distance_km": 3.5,
       "order_value_eur": 89.9, "weight_kg": 2.4, "stock_available": 1,
       "preparation_time_min": 18, "carrier_capacity": 0.85,
       "weather": "normal", "delivery_zone": "centre", "customer_type": "premium"}'
```

## Mini IHM

IHM publique (`src/express_delivery/ui/`, image `ghcr.io/julcrm/ia-cloud-ui`, app Coolify
« Docker Image » à part) : les commandes de l'ERP qui arrivent et la prédiction OUI/NON du modèle
en service. Simple client de l'API : elle lit `GET /v1/erp-orders` et prédit par
`POST /v1/predictions`, avec la clé d'API gardée côté serveur. Le navigateur ne peut que lister
les dernières commandes et prédire l'une d'elles. Variables : `API_URL`, `API_KEY`.

Bouton « Lancer une démo » (si `SIMULATOR_URL` et `SIMULATOR_TOKEN` sont définis) : le simulateur
ERP génère 50 commandes datées du jour, qui arrivent dans l'IHM par Redpanda, DuckLake et l'API.
Bornes côté simulateur : une démo à la fois, 5 min entre deux, 1000 commandes par jour.

Rétention : l'historique de base de l'ERP (`ERP-00000001` à `ERP-00011000`) est gardé ; les
commandes live sont supprimées 30 jours après leur arrivée, dans DuckLake (job Dagster
`purge_erp_orders`, chaque nuit à 4 h, puis effacement des fichiers, snapshots gardés 7 jours)
et dans la base ERP (consumer `erp-postgres-sink`). Le topic `erp.orders` garde 7 jours.

```bash
API_URL=http://localhost:8000 API_KEY=<clé> uv run uvicorn --factory express_delivery.ui.app:from_env --port 8001
```

## Contribuer

Branches (`main`, `dev`, `feature/*`, `hotfix/*`), commits, fusion par pull request
une fois le pipeline au vert, ADR : voir [CONTRIBUTING.md](CONTRIBUTING.md).

## Structure du projet

```text
.
├── main.py              # commandes train et predict-batch
├── openapi.yml          # contrat de l'API
├── Dockerfile           # image de l'API
├── CODE_OF_CONDUCT.md   # code de conduite
├── CONTRIBUTING.md      # règles de travail
├── LICENSE              # licence MIT
├── SECURITY.md          # signaler une vulnérabilité, mesures en place
├── docs/adr/            # décisions d'architecture (PDF)
├── tests/               # tests de prédiction et de l'API
└── src/express_delivery/
    ├── abstractions/    # contrats (ABC) : sources, stockage, modèle, export
    ├── infrastructure/  # implémentations : dev/, mlflow/, ducklake/
    ├── domain/          # logique métier : qualité des données, entraînement, prédiction
    ├── pipelines.py     # TrainingPipeline, BatchPredictionPipeline
    ├── api/             # schémas Pydantic et routes FastAPI
    ├── ui/              # mini IHM : commandes ERP qui arrivent et prédiction
    ├── config.py        # constantes de production
    └── training_config.py
```

## Décisions d'architecture

| ADR | Sujet | Décision |
|-----|-------|----------|
| [ADR-0001](docs/adr/ADR-0001-stockage-commandes-clients.pdf) | Stockage des commandes | DuckLake : Parquet sur S3, catalogue PostgreSQL |
| [ADR-0002](docs/adr/ADR-0002-stockage-artefacts-modele.pdf) | Artefacts du modèle | Dossiers versionnés sur S3 et `current.json` (pour l'instant : `artifacts/` local, modèle entraîné au build de l'image) |
| [ADR-0003](docs/adr/ADR-0003-plateforme-deploiement.pdf) | Plateforme de déploiement | VPS netcup + Coolify |
| [ADR-0004](docs/adr/ADR-0004-cloud-on-premise-local.pdf) | Cloud, on-premise ou local | Cloud IaaS pour test et prod, local pour le dev |
| [ADR-0005](docs/adr/ADR-0005-strategie-deploiement.pdf) | Stratégie de déploiement | Rolling update de Coolify ; retour arrière par tag d'image GHCR `sha-<commit>` |
| [ADR-0006](docs/adr/ADR-0006-securisation.pdf) | Sécurisation | Défense en profondeur, clé d'API sur `/v1/*` |
| [ADR-0007](docs/adr/ADR-0007-source-donnees-erp.pdf) | Source des données ERP | Commandes de l'ERP intégrées depuis PostgreSQL, MongoDB non déployé |
| [ADR-0008](docs/adr/ADR-0008-monitoring-metriques.pdf) | Monitoring des métriques | Traceway auto-hébergé (DuckDB, Tailscale), tout en OpenTelemetry |
| [ADR-0009](docs/adr/ADR-0009-monitoring-traces.pdf) | Monitoring des traces | OpenTelemetry automatique + spans manuels sur les étapes métier, vers Traceway |
| [ADR-0010](docs/adr/ADR-0010-monitoring-logs.pdf) | Monitoring des logs | `logging` Python envoyé en OpenTelemetry, relié aux traces |
| [ADR-0011](docs/adr/ADR-0011-monitoring-performance-ml.pdf) | Performance du modèle | Métriques d'entraînement, dérive (PSI) et F1 récent calculés dans Dagster, alertes Traceway |

## Configuration

| Variable | Défaut (dev) | Rôle |
|----------|--------------|------|
| `DUCKLAKE_CATALOG` | `ducklake:data/catalog.ducklake` | Catalogue DuckLake ; `ducklake:postgres:` en production |
| `DUCKLAKE_DATA_PATH` | `data/lake/` | Fichiers Parquet ; `s3://<bucket>/<dossier>/` en production |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `localhost`, `5432`, `ia_cloud`, —, — | Connexion au catalogue PostgreSQL |
| `S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION` | `http://localhost:3900`, —, —, `us-east-1` | Accès à Garage (la région est obligatoire) |
| `API_KEY` | aucun | Clé exigée dans l'en-tête `X-API-Key` des routes `/v1/*` (secret Coolify en production) |
| `OTEL_SDK_DISABLED` | `true` | `false` pour envoyer traces et logs à Traceway (ADR-0008 à 0010) |
| `OTEL_EXPORTER_OTLP_HEADERS` | aucun | `Authorization=Bearer <jeton du projet Traceway ia-cloud>` (secret Coolify) |

Les images lancent leur processus avec `opentelemetry-instrument` : routes FastAPI, appels S3,
logs reliés à leur trace, plus des spans sur les étapes métier (prédiction, écriture DuckLake,
rechargement du modèle, étapes de l'entraînement). Les jobs Dagster et chaque lot du consumer ERP
sont des tâches (`retrain_model`, `monitor_model`, `purge_erp_orders`, `erp-orders-batch`). Le service est nommé
`ia-cloud-api`, `ia-cloud-ui`, `ia-cloud-dagster` ou `ia-cloud-erp-ingest`, avec la version
`sha-<commit>` de l'image.

## Licence

[MIT](LICENSE). Le contrat `openapi.yml` est fourni par le cours, pour un usage pédagogique.
