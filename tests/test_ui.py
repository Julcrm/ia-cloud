"""Mini IHM : simple client de l'API, sans accès direct au modèle ni au stockage."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_api import ORDER

from express_delivery.ui.app import Api, Simulator, create_app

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


class FakeSimulator:
    def __init__(self, start_code=202):
        self.calls = []
        self.start_code = start_code

    def runs(self, method="GET"):
        self.calls.append(method)
        if method == "POST":
            return self.start_code, {"running": self.start_code == 202, "message": "…"}
        return 200, {"running": False, "produced": 0, "orders": 50, "retry_after_seconds": 0}


def test_demo_is_hidden_when_the_simulator_is_not_configured():
    client = TestClient(create_app(FakeApi()))

    assert client.get("/api/demo").status_code == 404
    assert client.post("/api/demo", headers={"X-Demo": "1"}).status_code == 404


def test_demo_start_requires_the_custom_header_and_relays_limits():
    simulator = FakeSimulator(start_code=429)
    client = TestClient(create_app(FakeApi(), simulator))

    assert client.post("/api/demo").status_code == 403  # pas lancée depuis une page tierce
    assert simulator.calls == []
    assert client.post("/api/demo", headers={"X-Demo": "1"}).status_code == 429
    assert client.get("/api/demo").json()["orders"] == 50
    assert simulator.calls == ["POST", "GET"]


def test_misconfigured_simulator_fails_at_startup():
    with pytest.raises(ValueError):
        Simulator("erp-simulator:8080", "jeton")
