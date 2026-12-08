"""Point d'entrée : python main.py train | predict-batch"""

import argparse
import logging

from express_delivery.config import ORDERS_SOURCE
from express_delivery.infrastructure.dev.csv_predictions_writer import CsvPredictionsWriter
from express_delivery.infrastructure.dev.synthetic_orders_source import SyntheticOrdersSource
from express_delivery.infrastructure.ducklake.ducklake_orders_source import DuckLakeOrdersSource
from express_delivery.infrastructure.mlflow.mlflow_model_trainer import MlflowModelTrainer
from express_delivery.infrastructure.model_repository_factory import build_model_repository
from express_delivery.pipelines import BatchPredictionPipeline, TrainingPipeline


def build_commands():
    """Seul endroit qui choisit les implémentations concrètes."""
    # Commandes de l'ERP copiées dans DuckLake ; sans ORDERS_SOURCE=ducklake, données synthétiques.
    orders_source = (
        DuckLakeOrdersSource() if ORDERS_SOURCE == "ducklake" else SyntheticOrdersSource()
    )
    model_repository = build_model_repository()

    return {
        "train": TrainingPipeline(
            orders_source,
            MlflowModelTrainer(),
            model_repository,
        ),
        "predict-batch": BatchPredictionPipeline(
            orders_source,
            model_repository,
            CsvPredictionsWriter(),
        ),
    }


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    commands = build_commands()

    parser = argparse.ArgumentParser(
        description="Éligibilité des commandes à la livraison express."
    )
    parser.add_argument("command", choices=commands)
    args = parser.parse_args()

    commands[args.command].run()


if __name__ == "__main__":
    main()
