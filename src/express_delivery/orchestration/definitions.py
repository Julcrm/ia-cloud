"""Code location Dagster ia_cloud : réentraînement planifié du modèle sur les commandes de l'ERP,
et rétention des commandes live (démos) dans DuckLake.

Servie en gRPC sur le port 4000 au dagster-workspace du VPS, comme les autres projets.
Les runs s'exécutent dans ce conteneur (DefaultRunLauncher du workspace).
"""

from dagster import (
    DefaultScheduleStatus,
    Definitions,
    MaterializeResult,
    ScheduleDefinition,
    asset,
    define_asset_job,
)
from opentelemetry import trace
from opentelemetry.trace import SpanKind

from express_delivery.config import LIVE_RETENTION_DAYS
from express_delivery.infrastructure.ducklake.ducklake_erp_order_store import (
    purge_live_erp_orders,
)
from express_delivery.infrastructure.ducklake.ducklake_orders_source import DuckLakeOrdersSource
from express_delivery.infrastructure.mlflow.mlflow_model_trainer import MlflowModelTrainer
from express_delivery.infrastructure.model_repository_factory import build_model_repository
from express_delivery.pipelines import TrainingPipeline

# Chaque job est une tâche Traceway : span racine de type CONSUMER, nom stable (ADR-0009).
tracer = trace.get_tracer(__name__)


@asset(description="Modèle d'éligibilité express entraîné sur les commandes de l'ERP (DuckLake).")
def express_delivery_model() -> MaterializeResult:
    with tracer.start_as_current_span("retrain_model", kind=SpanKind.CONSUMER):
        model_card = TrainingPipeline(
            DuckLakeOrdersSource(), MlflowModelTrainer(), build_model_repository()
        ).run()
    served_f1 = model_card["promotion"]["served_model_f1"]
    return MaterializeResult(
        metadata={
            **model_card["metrics"],
            "training_rows": model_card["training_rows"],
            "test_rows": model_card["test_rows"],
            "ducklake_snapshot_id": model_card["data_source"]["ducklake_snapshot_id"],
            "published": model_card["promotion"]["published"],
            # -1 : aucun modèle en service à comparer (Dagster refuse None en métadonnée).
            "served_model_f1": -1.0 if served_f1 is None else served_f1,
        }
    )


@asset(
    description=(
        f"Rétention de lake.erp_orders : commandes live (démos) supprimées {LIVE_RETENTION_DAYS} "
        "jours après leur arrivée, puis effacées des fichiers ; l'historique de base reste."
    )
)
def erp_orders_retention() -> MaterializeResult:
    with tracer.start_as_current_span("purge_erp_orders", kind=SpanKind.CONSUMER) as span:
        deleted = purge_live_erp_orders()
        span.set_attribute("deleted_orders", deleted)
    return MaterializeResult(metadata={"deleted_orders": deleted})


retrain_model = define_asset_job("retrain_model", selection=[express_delivery_model])
purge_erp_orders = define_asset_job("purge_erp_orders", selection=[erp_orders_retention])

defs = Definitions(
    assets=[express_delivery_model, erp_orders_retention],
    jobs=[retrain_model, purge_erp_orders],
    schedules=[
        ScheduleDefinition(
            job=retrain_model,
            cron_schedule="0 3 * * *",
            execution_timezone="Europe/Paris",
            default_status=DefaultScheduleStatus.RUNNING,
        ),
        # Après le réentraînement : il voit encore les commandes de la veille.
        ScheduleDefinition(
            job=purge_erp_orders,
            cron_schedule="0 4 * * *",
            execution_timezone="Europe/Paris",
            default_status=DefaultScheduleStatus.RUNNING,
        ),
    ],
)
