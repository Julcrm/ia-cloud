"""Mini IHM publique : commandes de l'ERP qui arrivent et prédiction du modèle en service.

Simple client de l'API (GET /v1/erp-orders, POST /v1/predictions) : ne connaît ni le modèle ni
le stockage. La clé d'API reste côté serveur ; le navigateur ne peut lister que les dernières
commandes et prédire l'une d'elles, jamais envoyer une commande de son choix.
"""

import base64
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from express_delivery.ui.page import PAGE

LATEST = 50
CACHE_SECONDS = 3  # tous les visiteurs interrogent la liste toutes les 5 s : une lecture pour tous
# Champs de OrderFeatures (openapi.yml) : POST /v1/predictions refuse tout champ en trop.
FEATURES = (
    "order_id", "hour", "day_of_week", "weekend", "distance_km", "order_value_eur", "weight_kg",
    "stock_available", "preparation_time_min", "carrier_capacity", "weather", "delivery_zone",
    "customer_type",
)  # fmt: skip


def _csp_hash(tag):
    content = re.search(rf"<{tag}>(.*?)</{tag}>", PAGE, re.S).group(1)
    return "'sha256-" + base64.b64encode(hashlib.sha256(content.encode()).digest()).decode() + "'"


SECURITY_HEADERS = {
    # Seuls le script et le style de la page s'exécutent, aucune ressource externe.
    "Content-Security-Policy": (
        f"default-src 'none'; script-src {_csp_hash('script')}; style-src {_csp_hash('style')}; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class Api:
    """Appels à l'API avec la clé du serveur."""

    def __init__(self, url, key):
        # Échec au démarrage plutôt qu'une erreur 500 à chaque visite : le healthcheck échoue
        # et Coolify garde l'ancienne version.
        if not url.startswith(("http://", "https://")) or not key:
            raise ValueError(f"API_URL (http(s)://…) et API_KEY requis, API_URL reçu : {url!r}")
        self.url, self.key = url.rstrip("/"), key

    def call(self, path, body=None):
        request = urllib.request.Request(
            self.url + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"X-API-Key": self.key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            message = "Erreur de l'API."
            try:
                message = json.load(error).get("message", message)
            except ValueError:
                pass
            # 401 = clé du serveur invalide : problème de configuration, pas du visiteur.
            status = error.code if 400 <= error.code < 500 and error.code != 401 else 502
            raise HTTPException(status, message) from error
        except OSError as error:
            raise HTTPException(502, "API injoignable.") from error


class Simulator:
    """Démos du simulateur ERP (POST/GET /runs), jeton du serveur ; bornées côté simulateur."""

    def __init__(self, url, token):
        if not url.startswith(("http://", "https://")) or not token:
            raise ValueError(f"SIMULATOR_URL (http(s)://…) et SIMULATOR_TOKEN requis : {url!r}")
        self.url, self.token = url.rstrip("/"), token

    def runs(self, method="GET"):
        """(code HTTP, état) : 409 et 429 du simulateur sont relayés tels quels au visiteur."""
        request = urllib.request.Request(
            self.url + "/runs", method=method, headers={"Authorization": f"Bearer {self.token}"}
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            if error.code in (409, 429):
                return error.code, json.load(error)
            return 502, {"message": "Simulateur ERP indisponible."}
        except (OSError, ValueError):
            return 502, {"message": "Simulateur ERP injoignable."}


def create_app(api, simulator=None):
    app = FastAPI(
        title="IHM livraison express",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        telemetry={"auto_configure": False},  # traces exportées par opentelemetry-instrument
    )
    cache = {"at": float("-inf"), "orders": []}
    lock = threading.Lock()

    def latest_orders():
        with lock:  # une seule lecture même si plusieurs visiteurs arrivent en même temps
            if time.monotonic() - cache["at"] > CACHE_SECONDS:
                cache["orders"] = api.call(f"/v1/erp-orders?limit={LATEST}")
                cache["at"] = time.monotonic()
            return cache["orders"]

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    @app.get("/", response_class=HTMLResponse)
    def page():
        return PAGE

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/orders")
    def orders():
        return latest_orders()

    @app.get("/api/orders/{order_id}/prediction")
    def prediction(order_id: str):
        # Seules les dernières commandes de l'ERP se prédisent : pas de commande arbitraire.
        order = next((o for o in latest_orders() if o["order_id"] == order_id), None)
        if order is None:
            raise HTTPException(404, f"Commande {order_id} introuvable parmi les dernières reçues.")
        result = api.call("/v1/predictions", {key: order[key] for key in FEATURES})
        return {**result, "order": order}

    @app.get("/api/demo")
    def demo_status():
        if simulator is None:
            raise HTTPException(404, "Démo non configurée.")
        code, body = simulator.runs()
        return JSONResponse(body, status_code=code)

    @app.post("/api/demo")
    def start_demo(request: Request):
        if simulator is None:
            raise HTTPException(404, "Démo non configurée.")
        # En-tête personnalisé : un autre site ne peut pas l'envoyer sans pré-vérification CORS,
        # que cette app ne valide jamais. Pas de démo lancée depuis une page tierce.
        if request.headers.get("X-Demo") != "1":
            raise HTTPException(403, "Requête refusée.")
        code, body = simulator.runs("POST")
        return JSONResponse(body, status_code=code)

    return app


def from_env():
    """Fabrique pour uvicorn --factory : l'app n'est construite qu'au démarrage du serveur."""
    simulator_url = os.environ.get("SIMULATOR_URL", "")
    return create_app(
        Api(os.environ.get("API_URL", ""), os.environ.get("API_KEY", "")),
        # Sans SIMULATOR_URL, pas de bouton de démo.
        Simulator(simulator_url, os.environ.get("SIMULATOR_TOKEN", "")) if simulator_url else None,
    )
