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
from pet_adoption.data.schemas import CleanListingSchema
from pet_adoption.features.columns import FEATURES, INPUT_COLUMNS
from pet_adoption.models.train import build_cleaning, build_model, train


@pytest.fixture
def varied_data(make_prepared_data: ListingFactory) -> pd.DataFrame:
    """Anúncios de idades diferentes, com o alvo alternado."""
    return make_prepared_data(
        *[
            {"idade_meses": float(age), "adotado_rapido": ("Sim", "Nao")[age % 2]}
            for age in range(1, 41)
        ]
    )


def test_cleaning_follows_the_rules_of_the_clean_schema(
    make_listings: ListingFactory,
) -> None:
    listings = make_listings(
        {"idade_meses": 999.0, "porte": "GRANDE", "nome": None},
        {"idade_meses": -1.0, "quantidade": 11, "taxa_adocao": 1001.0},
        {"porte": "pequeno", "nome": "  ", "descricao": None},
    )

    cleaned = build_cleaning().fit_transform(listings)

    CleanListingSchema.validate(cleaned)
    assert sorted(cleaned.columns) == sorted(FEATURES)


def test_cleaning_reads_only_the_input_columns() -> None:
    cleaning = build_cleaning()

    columns = [column for _, _, group in cleaning.transformers for column in group]
    assert sorted(columns) == sorted(INPUT_COLUMNS)


def test_listing_age_does_not_change_the_prediction(
    experiment: ExperimentSettings, make_prepared_data: ListingFactory
) -> None:
    data = make_prepared_data({"adotado_rapido": "Sim"}, {"adotado_rapido": "Nao"})
    model = train(data, experiment)
    # dias_desde_listagem só se conhece depois da publicação: fora do contrato
    later = data.assign(dias_desde_listagem=data["dias_desde_listagem"] + 100)

    assert (model.predict_proba(data) == model.predict_proba(later)).all()


def test_listing_without_an_input_column_is_rejected(
    experiment: ExperimentSettings, make_prepared_data: ListingFactory
) -> None:
    data = make_prepared_data({"adotado_rapido": "Sim"}, {"adotado_rapido": "Nao"})
    model = train(data, experiment)

    with pytest.raises(ValueError, match="columns are missing: {'porte'}"):
        model.predict_proba(data.drop(columns="porte"))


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

    assert model.predict_proba(data[INPUT_COLUMNS]).shape == (2, 2)


def test_same_experiment_trains_the_same_model(varied_data: pd.DataFrame) -> None:
    experiment = load_experiment(EXPERIMENTS / "random_forest.yaml")

    first = train(varied_data, experiment).predict_proba(varied_data[INPUT_COLUMNS])
    second = train(varied_data, experiment).predict_proba(varied_data[INPUT_COLUMNS])

    assert (first == second).all()


def test_another_seed_trains_another_forest(varied_data: pd.DataFrame) -> None:
    experiment = load_experiment(EXPERIMENTS / "random_forest.yaml")
    other_seed = experiment.model_copy(update={"seed": experiment.seed + 1})

    first = train(varied_data, experiment).predict_proba(varied_data[INPUT_COLUMNS])
    second = train(varied_data, other_seed).predict_proba(varied_data[INPUT_COLUMNS])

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
