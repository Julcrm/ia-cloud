"""Constantes utiles en production, à la prédiction (cellules 3, 5, 20, 41 et 50)."""

import os
from pathlib import Path

RANDOM_STATE = 42

ARTIFACTS_DIR = Path("artifacts")

PROJECT_NAME = "eligibilite-livraison-express"
MODEL_VERSION = "1.0.0"

# Les identifiants et les dates brutes ne sont pas utilisés directement
# par le modèle dans cette première version.
FEATURE_COLUMNS = [
    "hour",
    "day_of_week",
    "weekend",
    "distance_km",
    "order_value_eur",
    "weight_kg",
    "stock_available",
    "preparation_time_min",
    "carrier_capacity",
    "weather",
    "delivery_zone",
    "customer_type",
]

MODEL_PATH = ARTIFACTS_DIR / "express_delivery_model.joblib"
FEATURES_PATH = ARTIFACTS_DIR / "features.json"
MODEL_CARD_PATH = ARTIFACTS_DIR / "model_card.json"

PREDICTIONS_PATH = ARTIFACTS_DIR / "batch_predictions.csv"

# Stockage des commandes (ADR-0001). Par défaut : catalogue et fichiers locaux.
# En production : DUCKLAKE_CATALOG="ducklake:postgres:" et DUCKLAKE_DATA_PATH="s3://...".
DUCKLAKE_CATALOG = os.environ.get("DUCKLAKE_CATALOG", "ducklake:data/catalog.ducklake")
DUCKLAKE_DATA_PATH = os.environ.get("DUCKLAKE_DATA_PATH", "data/lake/")

# Catalogue PostgreSQL, lu seulement si DUCKLAKE_CATALOG vaut "ducklake:postgres:".
POSTGRES_HOST = os.environ.get("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.environ.get("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.environ.get("POSTGRES_DB", "ia_cloud")
POSTGRES_USER = os.environ.get("POSTGRES_USER", "")
POSTGRES_PASSWORD = os.environ.get("POSTGRES_PASSWORD", "")

# Source de l'entraînement : "ducklake" (commandes de l'ERP copiées dans DuckLake) en test et en
# production ; par défaut données synthétiques (dev local, modèle entraîné au build de l'image).
ORDERS_SOURCE = os.environ.get("ORDERS_SOURCE", "synthetic")

# Flux des commandes de l'ERP (Redpanda), copié dans DuckLake par le consumer ERP.
KAFKA_BOOTSTRAP_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
ERP_ORDERS_TOPIC = os.environ.get("ERP_ORDERS_TOPIC", "erp.orders")

# Rétention : l'historique de base de l'ERP (ERP-00000001 à ERP-00011000) est gardé ; les
# commandes live (démos lancées depuis l'IHM) sont supprimées 30 jours après leur arrivée.
# Les snapshots DuckLake durent 7 jours : au-delà, les lignes supprimées disparaissent des
# fichiers et un entraînement ne se rejoue plus.
KEEP_ERP_HISTORY_ORDERS = int(os.environ.get("KEEP_ERP_HISTORY_ORDERS", "11000"))
LIVE_RETENTION_DAYS = int(os.environ.get("LIVE_RETENTION_DAYS", "30"))
SNAPSHOT_RETENTION_DAYS = int(os.environ.get("SNAPSHOT_RETENTION_DAYS", "7"))

# Stockage S3 (Garage), lu seulement si DUCKLAKE_DATA_PATH commence par "s3://".
# Garage refuse une signature sans région : us-east-1.
S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL", "http://localhost:3900")
AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
AWS_DEFAULT_REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")

# Artefacts du modèle sur S3/Garage (ADR-0002). Sans bucket : fichiers locaux (dev).
MODEL_S3_BUCKET = os.environ.get("MODEL_S3_BUCKET", "")

# Clé exigée sur les routes /v1/* (ADR-0006). Sans valeur, ces routes sont refusées.
API_KEY = os.environ.get("API_KEY")

# Seuil de décision par défaut, à choisir avec le métier.
DEFAULT_THRESHOLD = 0.5
