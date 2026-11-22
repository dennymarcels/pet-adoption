"""Testes da montagem e do treino do modelo."""

import pandas as pd
import pytest
from conftest import EXPERIMENTS, ListingFactory
from sklearn.base import BaseEstimator
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.svm import SVC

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


@pytest.mark.parametrize(
    ("model", "estimator_class"),
    [
        (
            {"name": "extra_trees", "n_estimators": 10, "min_samples_leaf": 2}
            | {"max_depth": None},
            ExtraTreesClassifier,
        ),
        (
            {"name": "hist_gradient_boosting", "learning_rate": 0.1}
            | {"max_iter": 20, "min_samples_leaf": 5},
            HistGradientBoostingClassifier,
        ),
    ],
    ids=["extra_trees", "hist_gradient_boosting"],
)
def test_new_ensembles_receive_the_hyperparameters_and_the_seed(
    model: dict[str, object], estimator_class: type[BaseEstimator]
) -> None:
    experiment = ExperimentSettings.model_validate({"seed": 7, "model": model})

    estimator = build_model(experiment).named_steps["model"]

    assert isinstance(estimator, estimator_class)
    hyperparameters = experiment.model.model_dump(exclude={"name"})
    assert estimator.get_params() | hyperparameters == estimator.get_params()
    assert estimator.random_state == 7


def test_knn_has_no_seed() -> None:
    experiment = ExperimentSettings.model_validate(
        {"seed": 7, "model": {"name": "knn", "n_neighbors": 5, "weights": "distance"}}
    )

    estimator = build_model(experiment).named_steps["model"]

    assert isinstance(estimator, KNeighborsClassifier)
    assert (estimator.n_neighbors, estimator.weights) == (5, "distance")


def test_svm_is_calibrated_in_a_single_model() -> None:
    experiment = ExperimentSettings.model_validate(
        {"seed": 7, "model": {"name": "svm", "C": 2.0, "gamma": 0.01}}
    )

    estimator = build_model(experiment).named_steps["model"]

    assert isinstance(estimator, CalibratedClassifierCV)
    assert estimator.ensemble is False
    assert isinstance(estimator.estimator, SVC)
    assert (estimator.estimator.C, estimator.estimator.gamma) == (2.0, 0.01)
    assert estimator.estimator.random_state == 7
