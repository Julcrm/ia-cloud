"""Suivi du modèle en production (ADR-0011) : référence, PSI, commandes des dernières 24 h."""

import json

from test_ducklake_orders_source import erp_order, write
from test_training_pipeline import InMemoryRepository, train

from express_delivery.config import FEATURE_COLUMNS
from express_delivery.domain.monitoring import build_reference, drift, monitor, psi
from express_delivery.infrastructure.dev.synthetic_orders_source import SyntheticOrdersSource
from express_delivery.infrastructure.ducklake.ducklake_order_store import connect_lake
from express_delivery.infrastructure.ducklake.ducklake_orders_source import recent_erp_orders
from express_delivery.training_config import TARGET_COLUMN


def orders():
    return SyntheticOrdersSource().load()


def test_psi_is_zero_for_identical_distributions_and_grows_with_shift():
    assert psi([0.5, 0.5], [0.5, 0.5]) == 0
    assert psi([0.5, 0.5], [0.9, 0.1]) > 0.2
    assert psi([1.0, 0.0], [0.5, 0.5]) < float("inf")  # classe vide : pas d'infini


def test_no_drift_on_training_data_and_drift_on_shifted_data():
    data = orders()
    reference = build_reference(data[FEATURE_COLUMNS], data[TARGET_COLUMN])
    json.dumps(reference)  # enregistrée dans la fiche du modèle

    assert max(drift(reference, data[FEATURE_COLUMNS]).values()) < 0.01

    shifted = data[FEATURE_COLUMNS].copy()
    shifted["distance_km"] *= 3
    shifted["weather"] = "neige"
    psis = drift(reference, shifted)
    assert psis["distance_km"] > 0.2
    assert psis["weather"] > 0.2
    assert psis["hour"] < 0.01


def test_trained_model_carries_its_reference_and_is_monitored():
    repository = InMemoryRepository()
    card = train(repository)

    result = monitor(repository.load(), card["reference"], orders())

    assert result["orders"] > 0
    assert result["f1_score"] > 0.5
    assert 0 < result["predicted_positive_rate"] < 1
    assert set(result["psi"]) == set(FEATURE_COLUMNS)


def test_model_without_reference_is_monitored_without_drift():
    repository = InMemoryRepository()
    train(repository)

    assert monitor(repository.load(), None, orders())["psi"] == {}


def test_recent_erp_orders_are_the_last_24_hours(tmp_path):
    lake = (f"ducklake:{tmp_path}/catalog.ducklake", f"{tmp_path}/lake/")
    write(lake, [erp_order(f"ERP-0000000{i}", 1, 20.0) for i in (1, 2)])
    connection = connect_lake(*lake)
    connection.execute(
        "UPDATE lake.erp_orders SET ingested_at = now()::TIMESTAMP - INTERVAL 2 DAY "
        "WHERE order_id = 'ERP-00000001'"
    )
    connection.close()

    recent = recent_erp_orders(24, lambda: connect_lake(*lake))

    assert recent["order_id"].tolist() == ["ERP-00000002"]
    assert recent["weather"].tolist() == ["pluie"]  # vocabulaire du modèle
    assert recent[TARGET_COLUMN].notna().all()  # cible recalculée


def test_no_recent_erp_orders(tmp_path):
    lake = (f"ducklake:{tmp_path}/catalog.ducklake", f"{tmp_path}/lake/")
    write(lake, [erp_order("ERP-00000001", 1, 20.0)])
    connection = connect_lake(*lake)
    connection.execute("UPDATE lake.erp_orders SET ingested_at = now()::TIMESTAMP - INTERVAL 2 DAY")
    connection.close()

    assert recent_erp_orders(24, lambda: connect_lake(*lake)).empty
