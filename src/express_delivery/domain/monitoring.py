"""Suivi du modèle en production (ADR-0011) : référence des données d'entraînement, dérive (PSI)
et performance sur les commandes récentes, avec la cible recalculée par la règle métier."""

import numpy as np
from sklearn.metrics import f1_score

from express_delivery.config import FEATURE_COLUMNS
from express_delivery.training_config import (
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    TARGET_COLUMN,
)

# Part minimale d'une classe : une classe vide rendrait le PSI infini.
EPSILON = 1e-4


def build_reference(X, y):
    """Distribution des données d'entraînement, enregistrée avec le modèle (fiche du modèle) :
    déciles des variables numériques, fréquences des catégorielles, part de « oui »."""
    numeric = {}
    for feature in NUMERIC_FEATURES:
        values = X[feature].dropna()
        edges = np.unique(np.quantile(values, np.linspace(0.1, 0.9, 9)))
        numeric[feature] = {"edges": edges.tolist(), "shares": _bin_shares(values, edges)}
    categorical = {
        feature: {str(k): float(v) for k, v in X[feature].value_counts(normalize=True).items()}
        for feature in CATEGORICAL_FEATURES
    }
    return {"numeric": numeric, "categorical": categorical, "positive_rate": float(y.mean())}


def psi(expected, actual):
    """Population Stability Index entre deux répartitions sur les mêmes classes."""
    expected = np.clip(np.asarray(expected, dtype=float), EPSILON, None)
    actual = np.clip(np.asarray(actual, dtype=float), EPSILON, None)
    return float(np.sum((actual - expected) * np.log(actual / expected)))


def drift(reference, X):
    """PSI de chaque variable des commandes X par rapport à la référence."""
    result = {}
    for feature, ref in reference["numeric"].items():
        values = X[feature].dropna()
        result[feature] = psi(ref["shares"], _bin_shares(values, np.asarray(ref["edges"])))
    for feature, ref in reference["categorical"].items():
        actual = X[feature].astype(str).value_counts(normalize=True)
        # Une catégorie absente de l'entraînement compte comme une classe de plus.
        categories = sorted(set(ref) | set(actual.index))
        result[feature] = psi(
            [ref.get(c, 0.0) for c in categories], [actual.get(c, 0.0) for c in categories]
        )
    return result


def monitor(model, reference, orders_clean):
    """Commandes récentes nettoyées -> nombre, part de « oui » prédite, F1 avec la cible
    recalculée, PSI par variable (vide si le modèle n'a pas de référence)."""
    X = orders_clean[FEATURE_COLUMNS]
    y_pred = model.predict(X)
    return {
        "orders": len(X),
        "predicted_positive_rate": float(np.mean(y_pred)),
        "f1_score": float(f1_score(orders_clean[TARGET_COLUMN], y_pred, zero_division=0)),
        "psi": drift(reference, X) if reference else {},
    }


def _bin_shares(values, edges):
    """Part des valeurs dans chaque intervalle délimité par edges (len(edges) + 1 classes)."""
    counts = np.bincount(np.searchsorted(edges, values, side="right"), minlength=len(edges) + 1)
    return (counts / max(len(values), 1)).tolist()
