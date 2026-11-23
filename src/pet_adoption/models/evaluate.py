"""Avaliação do modelo: no conjunto de teste e na validação cruzada."""

__all__ = ["evaluate", "evaluate_folds"]

from collections.abc import Iterator

import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold

from pet_adoption.config import ExperimentSettings, SelectionSettings
from pet_adoption.features.columns import INPUT_COLUMNS, TARGET
from pet_adoption.models.protocols import SupportsPredictProba
from pet_adoption.models.train import build_model


def evaluate(model: SupportsPredictProba, test_data: pd.DataFrame) -> dict[str, float]:
    """Calcula as métricas definidas no notebook antes de qualquer experimento.

    Args:
        model: modelo treinado, com o método `predict_proba`.
        test_data: anúncios de teste, com os campos do contrato de entrada e o alvo.

    Returns:
        A ROC AUC, a *average precision* e o *Brier score*, pelo nome.
    """
    probabilities = model.predict_proba(test_data[INPUT_COLUMNS])[:, 1]
    return {
        "roc_auc": roc_auc_score(test_data[TARGET], probabilities),
        "average_precision": average_precision_score(test_data[TARGET], probabilities),
        "brier": brier_score_loss(test_data[TARGET], probabilities),
    }


def evaluate_folds(
    experiment: ExperimentSettings,
    train_data: pd.DataFrame,
    selection: SelectionSettings,
) -> Iterator[dict[str, float]]:
    """Avalia o experimento em cada dobra da validação cruzada do conjunto de treino.

    As dobras são estratificadas e dependem só da semente da regra de seleção:
    modelos avaliados com a mesma regra veem as mesmas dobras.

    Args:
        experiment: o modelo, com os hiperparâmetros, e a semente.
        train_data: anúncios de treino, com os campos do contrato de entrada e o alvo.
        selection: o número de dobras e a semente da divisão.

    Yields:
        As métricas de cada dobra, à medida que ela é avaliada.
    """
    folds = StratifiedKFold(
        n_splits=selection.folds, shuffle=True, random_state=selection.seed
    )
    for fit_rows, score_rows in folds.split(train_data, train_data[TARGET]):
        fit_data, score_data = train_data.iloc[fit_rows], train_data.iloc[score_rows]
        model = build_model(experiment).fit(fit_data[INPUT_COLUMNS], fit_data[TARGET])
        yield evaluate(model, score_data)
