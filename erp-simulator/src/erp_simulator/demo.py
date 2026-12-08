"""Démos lancées depuis l'IHM publique : flux live borné, piloté par une route HTTP interne.

Le bouton est public : chaque démo est bornée (taille fixe, une seule à la fois, délai entre
deux démos, plafond par jour). La route n'est joignable que sur le réseau Docker et exige un
jeton partagé avec l'IHM.
"""

from __future__ import annotations

import hmac
import json
import logging
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

from generator import OrderGenerator

if TYPE_CHECKING:  # storage importe psycopg et confluent_kafka, inutiles ici
    from storage import OrderWriter


class DemoRunner:
    def __init__(
        self,
        writer: OrderWriter,
        next_sequence: int,
        logger: logging.Logger,
        orders: int = 50,
        cooldown_seconds: float = 300,
        daily_limit: int = 1000,
        batch_size: int = 5,
        interval_seconds: float = 5,
        clock=time.time,
        sleep=time.sleep,
    ) -> None:
        self.writer, self.logger = writer, logger
        self.sequence = next_sequence
        self.orders, self.cooldown, self.daily_limit = orders, cooldown_seconds, daily_limit
        self.batch_size, self.interval = batch_size, interval_seconds
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.running, self.produced, self.finished_at = False, 0, None
        self.day, self.day_count = None, 0

    def status(self) -> dict[str, object]:
        with self.lock:
            return self._status()

    def _status(self) -> dict[str, object]:
        now = self.clock()
        wait = 0 if self.finished_at is None else max(0, self.cooldown - (now - self.finished_at))
        today = datetime.fromtimestamp(now).date()
        used = self.day_count if self.day == today else 0
        return {
            "running": self.running,
            "produced": self.produced,
            "orders": self.orders,
            "retry_after_seconds": 0 if self.running else round(wait),
            "remaining_today": max(0, self.daily_limit - used),
        }

    def start(self) -> tuple[int, dict[str, object]]:
        """(code HTTP, état) : 202 lancée, 409 déjà en cours, 429 trop tôt ou plafond du jour."""
        with self.lock:
            status = self._status()
            if self.running:
                return 409, {**status, "message": "Une démo est déjà en cours."}
            if status["retry_after_seconds"]:
                return 429, {**status, "message": "Prochaine démo possible dans quelques minutes."}
            if status["remaining_today"] < self.orders:
                return 429, {**status, "message": "Plafond de commandes du jour atteint."}
            today = datetime.fromtimestamp(self.clock()).date()
            if self.day != today:
                self.day, self.day_count = today, 0
            self.day_count += self.orders  # réservé dès le lancement
            self.running, self.produced = True, 0
            threading.Thread(target=self._run, daemon=True).start()
            return 202, {**self._status(), "message": "Démo lancée."}

    def _run(self) -> None:
        try:
            while self.produced < self.orders:
                size = min(self.batch_size, self.orders - self.produced)
                now = datetime.fromtimestamp(self.clock())
                orders = [
                    {**OrderGenerator.build(sequence, now.date()), "hour": now.hour}
                    for sequence in range(self.sequence, self.sequence + size)
                ]
                self.writer.write(orders)
                with self.lock:
                    self.sequence += size
                    self.produced += size
                self.logger.info("Démo : %d/%d commandes.", self.produced, self.orders)
                if self.produced < self.orders:
                    self.sleep(self.interval)
        except Exception:
            self.logger.exception("Démo interrompue.")
        finally:
            with self.lock:
                self.running, self.finished_at = False, self.clock()


def make_server(runner: DemoRunner, token: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, body: dict[str, object]) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self) -> bool:
            received = self.headers.get("Authorization", "")
            return hmac.compare_digest(received.encode(), f"Bearer {token}".encode())

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                return self._reply(200, {"status": "ok"})
            if self.path != "/runs":
                return self._reply(404, {"message": "Route inconnue."})
            if not self._authorized():
                return self._reply(401, {"message": "Jeton invalide."})
            self._reply(200, runner.status())

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/runs":
                return self._reply(404, {"message": "Route inconnue."})
            if not self._authorized():
                return self._reply(401, {"message": "Jeton invalide."})
            self._reply(*runner.start())

        def log_message(self, *_args) -> None:
            pass

    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


def serve(runner: DemoRunner, token: str, port: int, logger: logging.Logger) -> None:
    logger.info("Démos pilotées sur le port %d.", port)
    make_server(runner, token, port).serve_forever()
