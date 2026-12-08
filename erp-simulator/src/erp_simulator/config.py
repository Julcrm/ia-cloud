"""Configuration du scénario ERP."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class SimulationConfig:
    kafka_bootstrap_servers: str
    kafka_topic: str = "erp.orders"
    batch_size: int = 5
    interval_seconds: float = 5.0
    postgres_old_history_orders: int = 10_000
    recent_history_orders: int = 1_000
    live_order_limit: int = 0
    # Mode service : démos bornées lancées depuis l'IHM (vide = flux live classique).
    demo_token: str = ""
    control_port: int = 8080
    demo_orders: int = 50
    demo_cooldown_seconds: float = 300
    demo_daily_limit: int = 1000
    log_level: str = "INFO"
    today: date = date.today()

    @classmethod
    def from_environment(cls) -> SimulationConfig:
        return cls(
            kafka_bootstrap_servers=os.environ["KAFKA_BOOTSTRAP_SERVERS"],
            kafka_topic=os.getenv("KAFKA_TOPIC", "erp.orders"),
            batch_size=int(os.getenv("BATCH_SIZE", "5")),
            interval_seconds=float(os.getenv("INTERVAL_SECONDS", "5")),
            postgres_old_history_orders=int(os.getenv("POSTGRES_HISTORY_ORDERS", "10000")),
            recent_history_orders=int(os.getenv("RECENT_HISTORY_ORDERS", "1000")),
            live_order_limit=int(os.getenv("LIVE_ORDER_LIMIT", "0")),
            demo_token=os.getenv("DEMO_TOKEN", ""),
            control_port=int(os.getenv("CONTROL_PORT", "8080")),
            demo_orders=int(os.getenv("DEMO_ORDERS", "50")),
            demo_cooldown_seconds=float(os.getenv("DEMO_COOLDOWN_SECONDS", "300")),
            demo_daily_limit=int(os.getenv("DEMO_DAILY_LIMIT", "1000")),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            today=date.today(),
        )
