"""Rétention : les commandes live (démos) disparaissent au bout de 30 jours, l'historique reste."""

from pathlib import Path

import duckdb
from test_ducklake_orders_source import erp_order, write

from express_delivery.infrastructure.ducklake.ducklake_erp_order_store import (
    purge_live_erp_orders,
)
from express_delivery.infrastructure.ducklake.ducklake_order_store import connect_lake


def test_old_live_orders_are_physically_deleted(tmp_path):
    lake = (f"ducklake:{tmp_path}/catalog.ducklake", f"{tmp_path}/lake/")
    history, old_live, recent_live = "ERP-00000005", "ERP-00000011", "ERP-00000012"
    write(lake, [erp_order(order_id, 1, 20.0) for order_id in (history, old_live, recent_live)])
    connection = connect_lake(*lake)
    connection.execute(
        "UPDATE lake.erp_orders SET ingested_at = now()::TIMESTAMP - INTERVAL 40 DAY "
        "WHERE order_id IN (?, ?)",
        [history, old_live],
    )
    connection.close()

    deleted = purge_live_erp_orders(
        lambda: connect_lake(*lake), keep_history=10, retention_days=30, snapshot_days=0
    )

    assert deleted == 1
    connection = connect_lake(*lake)
    kept = connection.execute("SELECT order_id FROM lake.erp_orders ORDER BY 1").fetchall()
    connection.close()
    assert kept == [(history,), (recent_live,)]
    # Plus aucune trace de la commande supprimée, ni dans les fichiers, ni dans le catalogue.
    for parquet in Path(tmp_path, "lake").rglob("*.parquet"):
        ids = duckdb.sql(f"SELECT order_id FROM '{parquet}'").fetchall()
        assert (old_live,) not in ids
    catalog = duckdb.connect(f"{tmp_path}/catalog.ducklake", read_only=True)
    inlined = [
        name
        for (name,) in catalog.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name LIKE 'ducklake_inlined_data_%_%'"
        ).fetchall()
    ]
    for name in inlined:
        columns = [c[0] for c in catalog.execute(f'DESCRIBE "{name}"').fetchall()]
        if "order_id" in columns:
            query = f'SELECT count(*) FROM "{name}" WHERE order_id = ?'
            assert catalog.execute(query, [old_live]).fetchone()[0] == 0
