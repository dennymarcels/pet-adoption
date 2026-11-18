"""Testes da montagem e do treino do modelo."""

import pandas as pd
import pytest
from conftest import EXPERIMENTS, ListingFactory
from sklearn.base import BaseEstimator
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression

from pet_adoption.config import ExperimentSettings, load_experiment
from pet_adoption.features.columns import FEATURES
from pet_adoption.models.train import build_model, train


@pytest.fixture
def varied_data(make_prepared_data: ListingFactory) -> pd.DataFrame:
    """Anúncios de idades diferentes, com o alvo alternado."""
    return make_prepared_data(
        *[
            {"idade_meses": float(age), "adotado_rapido": ("Sim", "Nao")[age % 2]}
            for age in range(1, 41)
        ]
    )


def test_every_feature_goes_through_the_preprocessing(
    experiment: ExperimentSettings,
) -> None:
    preprocessing = build_model(experiment).named_steps["preprocessing"]
    columns = [column for _, _, group in preprocessing.transformers for column in group]
    assert sorted(columns) == sorted(FEATURES)


@pytest.mark.parametrize(
    ("name", "estimator_class"),
    [
        ("dummy", DummyClassifier),
        ("logistic_regression", LogisticRegression),
        ("random_forest", RandomForestClassifier),
    ],
)
def test_estimator_comes_from_the_experiment(
    name: str, estimator_class: type[BaseEstimator]
) -> None:
    experiment = load_experiment(EXPERIMENTS / f"{name}.yaml")

    estimator = build_model(experiment).named_steps["model"]

    assert isinstance(estimator, estimator_class)
    hyperparameters = experiment.model.model_dump(exclude={"name"})
    assert estimator.get_params() | hyperparameters == estimator.get_params()
    assert estimator.random_state == experiment.seed


def test_model_trains_and_predicts_with_missing_values(
    experiment: ExperimentSettings, make_prepared_data: ListingFactory
) -> None:
    data = make_prepared_data(
        {"adotado_rapido": "Sim", "idade_meses": None, "vacinado": None},
        {"adotado_rapido": "Nao", "taxa_adocao": None, "castrado": None},
    )

    model = train(data, experiment)

    assert model.predict_proba(data[FEATURES]).shape == (2, 2)


def test_same_experiment_trains_the_same_model(varied_data: pd.DataFrame) -> None:
    experiment = load_experiment(EXPERIMENTS / "random_forest.yaml")

    first = train(varied_data, experiment).predict_proba(varied_data[FEATURES])
    second = train(varied_data, experiment).predict_proba(varied_data[FEATURES])

    assert (first == second).all()


def test_another_seed_trains_another_forest(varied_data: pd.DataFrame) -> None:
    experiment = load_experiment(EXPERIMENTS / "random_forest.yaml")
    other_seed = experiment.model_copy(update={"seed": experiment.seed + 1})

    first = train(varied_data, experiment).predict_proba(varied_data[FEATURES])
    second = train(varied_data, other_seed).predict_proba(varied_data[FEATURES])

    assert (first != second).any()
