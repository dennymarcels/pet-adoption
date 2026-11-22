"""Testes da avaliação do modelo."""

import numpy as np
import pytest
from conftest import ListingFactory
from pytest_mock import MockerFixture

from pet_adoption.config import ExperimentSettings, SelectionSettings
from pet_adoption.models.evaluate import evaluate, evaluate_folds


def test_metrics_use_the_probability_of_quick_adoption(
    mocker: MockerFixture, make_prepared_data: ListingFactory
) -> None:
    model = mocker.Mock()
    # a 2ª coluna ordena os anúncios sem erro: os adotados rápido têm as maiores
    model.predict_proba.return_value = np.array(
        [[0.1, 0.9], [0.8, 0.2], [0.3, 0.7], [0.6, 0.4]]
    )
    test_data = make_prepared_data(
        {"adotado_rapido": "Sim"},
        {"adotado_rapido": "Nao"},
        {"adotado_rapido": "Sim"},
        {"adotado_rapido": "Nao"},
    )

    metrics = evaluate(model, test_data)

    assert metrics["roc_auc"] == 1.0
    assert metrics["average_precision"] == 1.0
    assert metrics["brier"] == pytest.approx(0.075)


def test_folds_are_evaluated_one_by_one_and_repeat_with_the_seed(
    experiment: ExperimentSettings, make_prepared_data: ListingFactory
) -> None:
    train_data = make_prepared_data(
        *[{"porte": "Pequeno", "adotado_rapido": "Sim"}] * 6,
        *[{"porte": "Grande", "adotado_rapido": "Nao"}] * 6,
    )
    selection = SelectionSettings(metric="roc_auc", folds=3, seed=7)

    first = list(evaluate_folds(experiment, train_data, selection))
    second = list(evaluate_folds(experiment, train_data, selection))

    assert len(first) == 3
    assert first == second
    assert {"roc_auc", "average_precision", "brier"} == set(first[0])
