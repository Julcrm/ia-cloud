"""Schémas de l'API, repris de components/schemas dans openapi.yml."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Weather = Literal["normal", "pluie", "neige", "orage"]
DeliveryZone = Literal["centre", "proche_banlieue", "banlieue", "rurale"]
CustomerType = Literal["standard", "premium"]


class OrderFeatures(BaseModel):
    """Caractéristiques d'une commande : les FEATURE_COLUMNS de la cellule 20."""

    model_config = ConfigDict(extra="forbid")

    order_id: str | None = Field(
        default=None,
        description="Identifiant métier de la commande. Généré par le serveur si absent.",
        examples=["CMD-000001"],
    )
    hour: int = Field(ge=0, le=23, examples=[14])
    day_of_week: int = Field(ge=0, le=6, description="0 = lundi ... 6 = dimanche", examples=[2])
    weekend: Literal[0, 1] = Field(examples=[0])
    distance_km: float = Field(ge=0, examples=[3.5])
    order_value_eur: float = Field(ge=0, examples=[89.9])
    weight_kg: float = Field(ge=0, examples=[2.4])
    stock_available: Literal[0, 1] = Field(examples=[1])
    preparation_time_min: float = Field(ge=0, examples=[18])
    carrier_capacity: float = Field(ge=0, le=1, examples=[0.85])
    weather: Weather
    delivery_zone: DeliveryZone
    customer_type: CustomerType


class ErpOrder(BaseModel):
    """Commande de l'ERP dans le vocabulaire du modèle ; nulls possibles sur l'historique."""

    order_id: str = Field(examples=["ERP-00018100"])
    order_date: date | None = None
    hour: int
    day_of_week: int
    weekend: int | None = None
    distance_km: float
    order_value_eur: float
    weight_kg: float
    stock_available: int
    preparation_time_min: float | None = None
    carrier_capacity: float
    weather: str | None = None
    delivery_zone: str | None = None
    customer_type: str | None = None


class OrderAccepted(BaseModel):
    order_id: str = Field(examples=["CMD-000001"])
    status: Literal["accepted"]


class Prediction(BaseModel):
    """Résultat d'une prédiction, aligné sur la cellule 34 du notebook."""

    order_id: str = Field(examples=["CMD-000001"])
    express_eligible: bool
    decision: Literal["oui", "non"]
    probability: float = Field(ge=0, le=1, examples=[0.8734])
    model_version: str = Field(examples=["1.0.0"])
    predicted_at: datetime
    latency_ms: float | None = Field(
        default=None,
        description="Temps de calcul de la prédiction, pour l'observabilité (séance 7)",
    )


class ModelCard(BaseModel):
    """Model card de la cellule 55 du notebook."""

    project: str = Field(examples=["eligibilite-livraison-express"])
    model_version: str = Field(examples=["1.0.0"])
    model_type: str = Field(examples=["Logistic regression"])
    task: str = Field(examples=["binary classification"])
    target: str = Field(examples=["express_eligible"])
    threshold: float = Field(examples=[0.5])
    trained_at: datetime | None = None
    features: list[str]
    metrics: dict[str, float] = Field(
        examples=[
            {"accuracy": 0.86, "precision": 0.88, "recall": 0.84, "f1_score": 0.86, "roc_auc": 0.93}
        ]
    )
    limitations: list[str] | None = None


class HealthStatus(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


class ReadinessStatus(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, str]
    version: str | None = None


class Error(BaseModel):
    error: str = Field(
        description="Code d'erreur stable, branchable côté client", examples=["validation_error"]
    )
    message: str = Field(description="Message destiné à l'humain, non contractuel")
    details: list[str] | None = None
