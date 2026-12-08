"""API HTTP, contrat : openapi.yml (opérations des séances 1 et 3).

Lancement depuis la racine du projet :
    uv run uvicorn express_delivery.api.app:app
"""

import logging
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace

from express_delivery.abstractions.model_repository import ModelRepository
from express_delivery.api.schemas import (
    ErpOrder,
    Error,
    HealthStatus,
    ModelCard,
    OrderAccepted,
    OrderFeatures,
    Prediction,
    ReadinessStatus,
)
from express_delivery.config import API_KEY, MODEL_VERSION, PROJECT_NAME
from express_delivery.domain.prediction import OrderEligibilityPredictor
from express_delivery.infrastructure.ducklake.ducklake_order_store import DuckLakeOrderStore
from express_delivery.infrastructure.ducklake.ducklake_orders_source import latest_erp_orders
from express_delivery.infrastructure.model_repository_factory import build_model_repository

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)


class ApiError(Exception):
    """Erreur renvoyée au client au format du schéma Error."""

    def __init__(self, status_code, error, message):
        self.status_code = status_code
        self.error = error
        self.message = message


def error_response(status_code, error, message, details=None):
    body = Error(error=error, message=message, details=details)
    return JSONResponse(status_code=status_code, content=body.model_dump(exclude_none=True))


def try_or_none(build):
    """Le service démarre même si une dépendance manque : /health/ready le signale."""
    try:
        return build()
    except Exception as error:
        logger.warning("Démarrage dégradé : %s: %s", type(error).__name__, error)
        return None


def predict(order_data, model, model_version=None):
    with tracer.start_as_current_span("predict") as span:
        span.set_attribute("order_id", order_data["order_id"])
        start = time.perf_counter()
        result = OrderEligibilityPredictor.predict_order_eligibility(order_data, model)
        latency_ms = (time.perf_counter() - start) * 1000
        span.set_attribute("model_version", model_version or result["model_version"])
        span.set_attribute("decision", result["decision"])

    return Prediction(
        order_id=order_data["order_id"],
        express_eligible=result["express_eligible"],
        decision=result["decision"],
        probability=result["probability"],
        # Version réellement chargée (id du dossier S3), à défaut celle du code.
        model_version=model_version or result["model_version"],
        predicted_at=datetime.fromisoformat(result["prediction_timestamp"]).replace(tzinfo=UTC),
        latency_ms=round(latency_ms, 2),
    )


def predict_in_background(order_data, model, model_version=None):
    """Prédiction asynchrone d'une commande collectée. Stockage : séance 5."""
    if model is None:
        logger.warning("Commande %s non prédite : aucun modèle chargé.", order_data["order_id"])
        return
    prediction = predict(order_data, model, model_version)
    logger.info(
        "Prédiction asynchrone : commande %s, décision %s, modèle %s.",
        prediction.order_id,
        prediction.decision,
        prediction.model_version,
    )


def is_valid_api_key(received, api_key):
    """Comparaison en temps constant ; sans clé configurée, rien n'est accepté."""
    if not api_key or received is None:
        return False
    return secrets.compare_digest(received.encode(), api_key.encode())


def with_order_id(order: OrderFeatures):
    order_data = order.model_dump()
    order_data["order_id"] = order.order_id or f"CMD-{uuid.uuid4().hex}"
    return order_data


router = APIRouter()


@router.get(
    "/health",
    tags=["health"],
    operation_id="getHealth",
    summary="Sonde de vivacité",
    description=(
        "Répond 200 si le processus est vivant. Ne doit jamais dépendre d'une brique externe."
    ),
    openapi_extra={"x-session": 1},
)
def get_health() -> HealthStatus:
    return HealthStatus(status="ok", service=PROJECT_NAME, version=MODEL_VERSION)


def refresh_model(app):
    """Recharge le modèle si current.json pointe une autre version (ADR-0002), sans redémarrer.

    Déclenché par la sonde readiness, que l'orchestrateur appelle déjà régulièrement :
    pas de tâche de fond. Toute erreur laisse le modèle courant en place.
    """
    version = try_or_none(app.state.model_repository.current_version)
    if version is None or version == app.state.model_version:
        return
    with tracer.start_as_current_span("model.reload", attributes={"model_version": version}):
        model = try_or_none(app.state.model_repository.load)
        if model is None:
            return
        app.state.model = model
        app.state.model_card = try_or_none(app.state.model_repository.load_model_card)
        app.state.model_version = version
    logger.info("Modèle rechargé : version %s.", version)


@router.get(
    "/health/ready",
    tags=["health"],
    operation_id="getReadiness",
    summary="Sonde de disponibilité",
    description=(
        "Répond 200 uniquement si le service est capable de répondre à une prédiction\n"
        "(modèle chargé, dépendances joignables). C'est cette sonde qu'un orchestrateur\n"
        "utilise pour router le trafic."
    ),
    responses={503: {"model": ReadinessStatus, "description": "Le service n'est pas prêt"}},
    openapi_extra={"x-session": 1},
)
def get_readiness(request: Request) -> ReadinessStatus:
    refresh_model(request.app)
    checks = {
        "model": "loaded" if request.app.state.model is not None else "not_loaded",
        "order_store": "unreachable",
        "api_key": "configured" if request.app.state.api_key else "missing",
    }
    if request.app.state.order_store is not None:
        try:
            request.app.state.order_store.ping()
            checks["order_store"] = "reachable"
        except Exception:
            pass

    ready = checks == {"model": "loaded", "order_store": "reachable", "api_key": "configured"}
    status = ReadinessStatus(
        status="ready" if ready else "not_ready", checks=checks, version=MODEL_VERSION
    )
    if not ready:
        return JSONResponse(status_code=503, content=status.model_dump())
    return status


@router.post(
    "/v1/orders",
    status_code=202,
    tags=["orders"],
    operation_id="createOrder",
    summary="Enregistrer une commande à prédire",
    description=(
        "Collecte de données : la commande est persistée via votre `OrderStore` et mise en file\n"
        "d'attente pour prédiction. La réponse est immédiate, la prédiction est asynchrone."
    ),
    responses={
        422: {"model": Error, "description": "Commande invalide"},
        500: {"model": Error, "description": "Erreur interne"},
    },
    openapi_extra={"x-session": 1},
)
def create_order(
    order: OrderFeatures, request: Request, background_tasks: BackgroundTasks
) -> OrderAccepted:
    order_store = request.app.state.order_store
    if order_store is None:
        raise ApiError(
            500, "order_store_unavailable", "Le stockage des commandes est indisponible."
        )

    order_data = with_order_id(order)
    with tracer.start_as_current_span(
        "ducklake.add_order", attributes={"order_id": order_data["order_id"]}
    ):
        order_store.add(order_data)
    logger.info("Commande reçue : %s.", order_data["order_id"])
    state = request.app.state
    background_tasks.add_task(predict_in_background, order_data, state.model, state.model_version)

    return OrderAccepted(order_id=order_data["order_id"], status="accepted")


@router.get(
    "/v1/orders/{order_id}",
    tags=["orders"],
    operation_id="getOrder",
    summary="Relire une commande collectée",
    responses={404: {"model": Error, "description": "Commande inconnue"}},
    openapi_extra={"x-session": 1},
)
def get_order(order_id: str, request: Request) -> OrderFeatures:
    order_store = request.app.state.order_store
    if order_store is None:
        raise ApiError(
            500, "order_store_unavailable", "Le stockage des commandes est indisponible."
        )

    order = order_store.get(order_id)
    if order is None:
        raise ApiError(404, "order_not_found", f"Commande inconnue : {order_id}")
    return OrderFeatures(**order)


@router.post(
    "/v1/predictions",
    tags=["predictions"],
    operation_id="createPrediction",
    summary="Prédire l'éligibilité express d'une commande",
    description="Prédiction synchrone. C'est l'implémentation HTTP de la cellule 34 du notebook.",
    responses={
        422: {"model": Error, "description": "Commande invalide"},
        503: {"model": Error, "description": "Modèle indisponible"},
    },
    openapi_extra={"x-session": 1},
)
def create_prediction(order: OrderFeatures, request: Request) -> Prediction:
    model = request.app.state.model
    if model is None:
        raise ApiError(503, "model_unavailable", "Aucun modèle n'est chargé.")
    return predict(with_order_id(order), model, request.app.state.model_version)


@router.get(
    "/v1/model",
    tags=["model"],
    operation_id="getModelCard",
    summary="Métadonnées et métriques du modèle en service",
    description="Implémentation HTTP de la cellule 55 du notebook (model card).",
    responses={200: {"description": "Model card du modèle en service"}},
    openapi_extra={"x-session": 3},
)
def get_model_card(request: Request) -> ModelCard:
    # 503 non déclaré : le contrat ne prévoit que 200, comme pour le 401 du middleware.
    model_card = request.app.state.model_card
    if request.app.state.model is None or model_card is None:
        raise ApiError(503, "model_unavailable", "Aucun modèle n'est chargé.")
    return ModelCard(**model_card)


@router.get(
    "/v1/erp-orders",
    tags=["erp"],
    operation_id="listErpOrders",
    summary="Dernières commandes reçues de l'ERP",
    description=(
        "Commandes de l'ERP copiées dans DuckLake, de la plus ancienne à la plus récente, dans le\n"
        "vocabulaire du modèle. La cible simulée n'est pas renvoyée."
    ),
    responses={422: {"model": Error, "description": "Paramètre invalide"}},
)
def list_erp_orders(request: Request, limit: int = Query(50, ge=1, le=200)) -> list[ErpOrder]:
    return request.app.state.read_erp_orders(limit)


def create_app(
    build_order_store,
    model_repository: ModelRepository,
    api_key,
    read_erp_orders=latest_erp_orders,
) -> FastAPI:
    """Seul endroit de l'API qui choisit les implémentations concrètes."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.model = try_or_none(model_repository.load)
        app.state.model_card = try_or_none(model_repository.load_model_card)
        app.state.model_version = try_or_none(model_repository.current_version)
        app.state.order_store = try_or_none(build_order_store)
        yield

    app = FastAPI(
        title=f"{PROJECT_NAME} API",
        version=MODEL_VERSION,
        description="API de prédiction d'éligibilité à la livraison express.",
        lifespan=lifespan,
        # Traces exportées par opentelemetry-instrument (ADR-0009) : sans ça, FastAPI ajoute
        # son propre exporteur et chaque span part en double.
        telemetry={"auto_configure": False},
    )
    app.state.api_key = api_key
    app.state.read_erp_orders = read_erp_orders
    app.state.model_repository = model_repository
    app.include_router(router)

    # Middleware et non dépendance FastAPI : la clé n'apparaît pas dans /openapi.json,
    # qui reste identique au contrat openapi.yml (ADR-0006).
    @app.middleware("http")
    async def require_api_key(request: Request, call_next):
        if request.url.path.startswith("/v1/") and not is_valid_api_key(
            request.headers.get("X-API-Key"), api_key
        ):
            return error_response(401, "unauthorized", "Clé d'API absente ou invalide.")
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, error: ApiError):
        return error_response(error.status_code, error.error, error.message)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, error: RequestValidationError):
        details = [
            f"{'.'.join(str(part) for part in item['loc'][1:])} : {item['msg']}"
            for item in error.errors()
        ]
        return error_response(422, "validation_error", "Requête invalide.", details)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, error: Exception):
        # Enregistrée sur le span de la requête : elle devient une Issue dans Traceway.
        span = trace.get_current_span()
        span.record_exception(error)
        span.set_status(trace.Status(trace.StatusCode.ERROR, type(error).__name__))
        logger.exception("Erreur interne sur %s.", request.url.path)
        return error_response(500, "internal_error", "Erreur interne.")

    return app


app = create_app(DuckLakeOrderStore, build_model_repository(), API_KEY)
