"""Avaliação do modelo no conjunto de teste."""

__all__ = ["evaluate"]

import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from pet_adoption.features.columns import FEATURES, TARGET
from pet_adoption.models.protocols import SupportsPredictProba


def evaluate(model: SupportsPredictProba, test_data: pd.DataFrame) -> dict[str, float]:
    """Calcula as métricas definidas no notebook antes de qualquer experimento.

    Args:
        model: modelo treinado, com o método `predict_proba`.
        test_data: dados de teste, tratados, com os atributos e o alvo.

    Returns:
        A ROC AUC, a *average precision* e o *Brier score*, pelo nome.
    """
    probabilities = model.predict_proba(test_data[FEATURES])[:, 1]
    return {
        "roc_auc": roc_auc_score(test_data[TARGET], probabilities),
        "average_precision": average_precision_score(test_data[TARGET], probabilities),
        "brier": brier_score_loss(test_data[TARGET], probabilities),
    }
