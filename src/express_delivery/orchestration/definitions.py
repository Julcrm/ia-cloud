"""Code location Dagster ia_cloud : réentraînement planifié du modèle sur les commandes de l'ERP,
suivi du modèle en production (ADR-0011) et rétention des commandes live (démos) dans DuckLake.

Servie en gRPC sur le port 4000 au dagster-workspace du VPS, comme les autres projets.
Les runs s'exécutent dans ce conteneur (DefaultRunLauncher du workspace).
"""

from datetime import UTC, datetime

from dagster import (
    DefaultScheduleStatus,
    Definitions,
    MaterializeResult,
    ScheduleDefinition,
    asset,
    define_asset_job,
)
from opentelemetry import metrics, trace
from opentelemetry.trace import SpanKind

from express_delivery.config import LIVE_RETENTION_DAYS
from express_delivery.domain.data_quality import DataCleaner
from express_delivery.domain.monitoring import monitor
from express_delivery.infrastructure.ducklake.ducklake_erp_order_store import (
    purge_live_erp_orders,
)
from express_delivery.infrastructure.ducklake.ducklake_orders_source import (
    DuckLakeOrdersSource,
    recent_erp_orders,
)
from express_delivery.infrastructure.mlflow.mlflow_model_trainer import MlflowModelTrainer
from express_delivery.infrastructure.model_repository_factory import build_model_repository
from express_delivery.pipelines import TrainingPipeline

# Chaque job est une tâche Traceway : span racine de type CONSUMER, nom stable (ADR-0009).
tracer = trace.get_tracer(__name__)

# Métriques ML en jauges OpenTelemetry vers Traceway (ADR-0011) : tableaux de bord et alertes.
meter = metrics.get_meter(__name__)
_gauges = {}


def record(name, value, **attributes):
    if name not in _gauges:
        _gauges[name] = meter.create_gauge(name)
    _gauges[name].set(value, attributes)


def flush_metrics():
    """Le run se termine avant le prochain envoi périodique : on envoie tout de suite."""
    force_flush = getattr(metrics.get_meter_provider(), "force_flush", None)
    if force_flush:
        force_flush()


@asset(description="Modèle d'éligibilité express entraîné sur les commandes de l'ERP (DuckLake).")
def express_delivery_model() -> MaterializeResult:
    with tracer.start_as_current_span("retrain_model", kind=SpanKind.CONSUMER):
        model_card = TrainingPipeline(
            DuckLakeOrdersSource(), MlflowModelTrainer(), build_model_repository()
        ).run()
    served_f1 = model_card["promotion"]["served_model_f1"]
    for name in ("f1_score", "accuracy", "roc_auc"):
        record(f"ml.training.{name}", model_card["metrics"][name])
    if served_f1 is not None:
        record("ml.training.served_model_f1", served_f1)
    record("ml.training.published", int(model_card["promotion"]["published"]))
    record("ml.training.rows", model_card["training_rows"])
    flush_metrics()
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


@asset(
    description=(
        "Suivi du modèle en service sur les commandes des dernières 24 h (ADR-0011) : PSI de "
        "chaque variable, part de « oui » prédite, F1 avec la cible recalculée, âge du modèle."
    )
)
def model_monitoring() -> MaterializeResult:
    with tracer.start_as_current_span("monitor_model", kind=SpanKind.CONSUMER) as span:
        repository = build_model_repository()
        model_card = repository.load_model_card()
        trained_at = datetime.fromisoformat(model_card["trained_at"])
        age_days = (datetime.now(UTC) - trained_at).total_seconds() / 86400
        record("ml.model.age_days", age_days)

        orders = recent_erp_orders(24)
        orders = DataCleaner.clean_orders_data(orders) if len(orders) else orders
        record("ml.production.orders", len(orders))
        span.set_attribute("orders", len(orders))
        metadata = {"orders": len(orders), "model_age_days": age_days}
        if len(orders):  # sans commande, ni dérive ni F1 : l'alerte sur ml.production.orders le dit
            # Modèle d'avant l'ADR-0011 : pas de référence, pas de PSI jusqu'au prochain modèle.
            result = monitor(repository.load(), model_card.get("reference"), orders)
            record("ml.production.f1_score", result["f1_score"])
            record("ml.production.predicted_positive_rate", result["predicted_positive_rate"])
            for feature, value in result["psi"].items():
                record("ml.production.psi", value, feature=feature)
            metadata |= {
                "f1_score": result["f1_score"],
                "predicted_positive_rate": result["predicted_positive_rate"],
                "max_psi": max(result["psi"].values(), default=0.0),
            }
        flush_metrics()
    return MaterializeResult(metadata=metadata)


retrain_model = define_asset_job("retrain_model", selection=[express_delivery_model])
purge_erp_orders = define_asset_job("purge_erp_orders", selection=[erp_orders_retention])
monitor_model = define_asset_job("monitor_model", selection=[model_monitoring])

defs = Definitions(
    assets=[express_delivery_model, model_monitoring, erp_orders_retention],
    jobs=[retrain_model, monitor_model, purge_erp_orders],
    schedules=[
        ScheduleDefinition(
            job=retrain_model,
            cron_schedule="0 3 * * *",
            execution_timezone="Europe/Paris",
            default_status=DefaultScheduleStatus.RUNNING,
        ),
        # Après le réentraînement : suit le modèle qui vient d'être (ou non) publié.
        ScheduleDefinition(
            job=monitor_model,
            cron_schedule="30 3 * * *",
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
