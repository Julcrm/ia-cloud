from express_delivery.config import (
    DUCKLAKE_CATALOG,
    DUCKLAKE_DATA_PATH,
    KEEP_ERP_HISTORY_ORDERS,
    LIVE_RETENTION_DAYS,
    SNAPSHOT_RETENTION_DAYS,
)
from express_delivery.infrastructure.ducklake.ducklake_order_store import connect_lake

# Format de l'ERP (topic erp.orders), sans traduction : celle-ci reste à l'entraînement (ADR-0007).
ERP_COLUMNS = [
    "order_id",
    "order_date",
    "hour",
    "day_of_week",
    "weekend",
    "distance_km",
    "order_value_eur",
    "weight_kg",
    "stock_available",
    "preparation_time_min",
    "carrier_capacity",
    "weather",
    "delivery_zone",
    "customer_type",
]
_SCHEMA = """
    order_id VARCHAR NOT NULL, order_date DATE, hour INTEGER, day_of_week INTEGER,
    weekend INTEGER, distance_km DOUBLE, order_value_eur DOUBLE, weight_kg DOUBLE,
    stock_available INTEGER, preparation_time_min DOUBLE, carrier_capacity DOUBLE,
    weather VARCHAR, delivery_zone VARCHAR, customer_type VARCHAR
"""


class DuckLakeErpOrderStore:
    """Copie des commandes de l'ERP dans DuckLake (table `erp_orders`), alimentée par le topic.

    shortcut: l'unicité de order_id repose sur l'anti-jointure à l'insertion, valable avec un
    seul consumer qui écrit ; passer à une vue dédoublonnée (comme `orders`) s'il y en a plusieurs.
    """

    def __init__(self, catalog=DUCKLAKE_CATALOG, data_path=DUCKLAKE_DATA_PATH):
        self._connection = connect_lake(catalog, data_path)
        self._connection.execute(
            f"CREATE TABLE IF NOT EXISTS lake.erp_orders "
            f"({_SCHEMA}, ingested_at TIMESTAMP NOT NULL)"
        )
        self._connection.execute(f"CREATE TEMP TABLE erp_batch ({_SCHEMA})")

    def add_many(self, orders):
        """Ajoute les commandes absentes, renvoie le nombre de nouvelles lignes."""
        columns = ", ".join(ERP_COLUMNS)
        self._connection.execute("DELETE FROM erp_batch")
        self._connection.executemany(
            f"INSERT INTO erp_batch ({columns}) VALUES ({', '.join('?' for _ in ERP_COLUMNS)})",
            [[order.get(column) for column in ERP_COLUMNS] for order in orders],
        )
        # Une seule instruction : un snapshot DuckLake par lot.
        return self._connection.execute(f"""
            INSERT INTO lake.erp_orders ({columns}, ingested_at)
            SELECT {columns}, now()::TIMESTAMP
            FROM (SELECT DISTINCT ON (order_id) * FROM erp_batch) AS batch
            WHERE order_id NOT IN (SELECT order_id FROM lake.erp_orders)
        """).fetchone()[0]

    def count(self):
        return self._connection.execute("SELECT count(*) FROM lake.erp_orders").fetchone()[0]


def purge_live_erp_orders(
    connect=connect_lake,
    keep_history=KEEP_ERP_HISTORY_ORDERS,
    retention_days=LIVE_RETENTION_DAYS,
    snapshot_days=SNAPSHOT_RETENTION_DAYS,
):
    """Supprime les commandes live arrivées il y a plus de `retention_days` jours, puis efface
    physiquement ce qui n'est plus lu (renvoie le nombre de commandes supprimées).

    Un DELETE DuckLake ne fait que marquer les lignes : elles restent dans les données inlinées
    du catalogue et dans les fichiers Parquet. D'où, dans cet ordre : vidage des données inlinées
    en Parquet, réécriture des fichiers sans les lignes supprimées, expiration des snapshots,
    suppression des fichiers qui ne sont plus référencés.
    """
    connection = connect()
    try:
        deleted = connection.execute(
            "DELETE FROM lake.erp_orders WHERE order_id > ? "
            "AND ingested_at < now()::TIMESTAMP - to_days(?)",
            [f"ERP-{keep_history:08d}", retention_days],
        ).fetchone()[0]
        connection.execute("CALL ducklake_flush_inlined_data('lake')")
        connection.execute("CALL ducklake_rewrite_data_files('lake', delete_threshold => 0)")
        connection.execute(
            "CALL ducklake_expire_snapshots('lake', older_than => now() - to_days(?))",
            [snapshot_days],
        )
        connection.execute("CALL ducklake_cleanup_old_files('lake', cleanup_all => true)")
        return deleted
    finally:
        connection.close()
