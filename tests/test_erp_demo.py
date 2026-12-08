"""Démos bornées du simulateur ERP (erp-simulator/src/erp_simulator/demo.py)."""

import json
import logging
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "erp-simulator" / "src" / "erp_simulator"))
from demo import DemoRunner, make_server  # noqa: E402

NOW = datetime(2026, 12, 8, 14, 30).timestamp()


class Writer:
    def __init__(self):
        self.orders = []
        self.release = threading.Event()
        self.release.set()

    def write(self, orders):
        self.release.wait(5)
        self.orders.extend(orders)
        return len(orders)


def runner_for(writer, clock, **limits):
    return DemoRunner(writer, 11001, logging.getLogger("test"), clock=clock,
                      sleep=lambda _s: None, **limits)  # fmt: skip


def wait_until_done(runner):
    for _ in range(500):
        if not runner.status()["running"]:
            return
        time.sleep(0.01)
    raise AssertionError("démo jamais terminée")


def test_a_demo_writes_its_orders_dated_now():
    writer = Writer()
    runner = runner_for(writer, lambda: NOW, orders=12, batch_size=5)

    code, _ = runner.start()
    wait_until_done(runner)

    assert code == 202
    assert [o["order_id"] for o in writer.orders] == [f"ERP-{n:08d}" for n in range(11001, 11013)]
    assert {o["order_date"].isoformat() for o in writer.orders} == {"2026-12-08"}
    assert {o["hour"] for o in writer.orders} == {14}
    assert runner.status()["produced"] == 12


def test_one_demo_at_a_time_then_cooldown_then_daily_limit():
    writer, now = Writer(), [NOW]
    runner = runner_for(writer, lambda: now[0], orders=10, cooldown_seconds=300, daily_limit=20)

    writer.release.clear()  # la première démo reste en cours
    assert runner.start()[0] == 202
    assert runner.start()[0] == 409
    writer.release.set()
    wait_until_done(runner)

    code, status = runner.start()
    assert code == 429 and status["retry_after_seconds"] == 300

    now[0] += 301
    assert runner.start()[0] == 202
    wait_until_done(runner)
    now[0] += 301
    code, status = runner.start()
    assert code == 429 and status["remaining_today"] == 0  # 20 commandes déjà produites

    now[0] += 24 * 3600  # le plafond repart le lendemain
    assert runner.start()[0] == 202
    wait_until_done(runner)
    assert writer.orders[-1]["order_id"] == "ERP-00011030"  # numérotation continue


def call(port, method, token):
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/runs", method=method, headers={"Authorization": f"Bearer {token}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def test_control_route_requires_the_shared_token():
    runner = runner_for(Writer(), lambda: NOW, orders=5)
    server = make_server(runner, "secret", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        assert call(port, "POST", "mauvais")[0] == 401
        assert call(port, "GET", "mauvais")[0] == 401
        code, body = call(port, "POST", "secret")
        assert code == 202 and body["orders"] == 5
        wait_until_done(runner)
        assert call(port, "GET", "secret")[1]["produced"] == 5
    finally:
        server.shutdown()
