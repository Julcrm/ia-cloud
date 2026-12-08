"""Mini IHM : simple client de l'API, sans accès direct au modèle ni au stockage."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_api import ORDER

from express_delivery.ui.app import Api, create_app

ERP_ORDERS = [{**ORDER, "order_id": f"ERP-0000000{i}", "order_date": "2030-09-19"} for i in (1, 2)]


class FakeApi:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def call(self, path, body=None):
        self.calls.append((path, body))
        if self.fail:
            raise self.fail
        if path.startswith("/v1/erp-orders"):
            return ERP_ORDERS
        return {"order_id": body["order_id"], "decision": "oui", "probability": 0.8}


def test_orders_are_read_once_for_all_visitors():
    api = FakeApi()
    client = TestClient(create_app(api))

    assert client.get("/api/orders").json() == ERP_ORDERS
    client.get("/api/orders")

    assert api.calls == [("/v1/erp-orders?limit=50", None)]


def test_prediction_sends_only_the_model_features():
    api = FakeApi()
    client = TestClient(create_app(api))

    prediction = client.get("/api/orders/ERP-00000002/prediction").json()

    assert prediction["decision"] == "oui"
    assert prediction["order"]["order_date"] == "2030-09-19"
    sent = api.calls[-1]
    assert sent[0] == "/v1/predictions"
    assert "order_date" not in sent[1]  # OrderFeatures refuse tout champ en trop
    assert sent[1]["order_id"] == "ERP-00000002"


def test_only_latest_erp_orders_can_be_predicted():
    client = TestClient(create_app(FakeApi()))

    assert client.get("/api/orders/CMD-choisie/prediction").status_code == 404


@pytest.mark.parametrize("status", [502, 422])
def test_api_errors_are_relayed(status):
    client = TestClient(create_app(FakeApi(fail=HTTPException(status, "Erreur de l'API."))))

    response = client.get("/api/orders")

    assert response.status_code == status
    assert response.json()["detail"] == "Erreur de l'API."


def test_page_is_served_with_a_strict_csp():
    response = TestClient(create_app(FakeApi())).get("/")

    assert "Suivant" in response.text
    assert "script-src 'sha256-" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize(("url", "key"), [("api-erp", "k"), ("http://api-erp:8000", "")])
def test_misconfigured_api_fails_at_startup(url, key):
    with pytest.raises(ValueError):
        Api(url, key)
