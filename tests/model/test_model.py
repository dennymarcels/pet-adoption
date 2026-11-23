"""Testes do modelo candidato: rodam depois do treino, antes da promoção."""

import mlflow
import pandas as pd
import pytest
from conftest import ListingFactory
from mlflow.exceptions import MlflowException
from sklearn.dummy import DummyClassifier
from sklearn.pipeline import Pipeline

from pet_adoption.config import get_settings
from pet_adoption.data.domain import SIZES, SPECIES
from pet_adoption.data.extract import load_listings
from pet_adoption.data.split import split
from pet_adoption.features.columns import INPUT_COLUMNS, TARGET
from pet_adoption.models.evaluate import evaluate

pytestmark = pytest.mark.model

# quanto a ROC AUC do modelo precisa superar a da referência; a folga evita um
# teste que passa ou falha por um fio
MIN_AUC_GAIN = 0.15

Datasets = tuple[pd.DataFrame, pd.DataFrame]


@pytest.fixture(scope="module")
def model() -> Pipeline:
    """O candidato do registro, o modelo que a promoção avalia.

    Sem o servidor do MLflow ou sem um candidato, os testes são pulados.
    """
    settings = get_settings().mlflow
    mlflow.set_tracking_uri(settings.tracking_uri)
    try:
        model: Pipeline = mlflow.sklearn.load_model(
            f"models:/{settings.model_name}@challenger"
        )
    except MlflowException as error:
        pytest.skip(
            f"Sem o candidato no registro: rode `just mlflow` e `just train` ({error})"
        )
    return model


@pytest.fixture(scope="module")
def datasets() -> Datasets:
    """O treino e o teste dos anúncios preparados pelo pipeline, na mesma separação."""
    return split(load_listings(get_settings().paths.prepared))


@pytest.fixture(scope="module")
def baseline(datasets: Datasets) -> DummyClassifier:
    """A referência: um modelo que prevê sempre a classe mais frequente."""
    train_data, _ = datasets
    return DummyClassifier(strategy="most_frequent").fit(
        train_data[INPUT_COLUMNS], train_data[TARGET]
    )


def test_model_beats_baseline(
    model: Pipeline, baseline: DummyClassifier, datasets: Datasets
) -> None:
    _, test_data = datasets
    gain = (
        evaluate(model, test_data)["roc_auc"] - evaluate(baseline, test_data)["roc_auc"]
    )
    assert gain >= MIN_AUC_GAIN


@pytest.mark.parametrize(
    ("column", "value"),
    [("porte", size) for size in SIZES] + [("tipo", species) for species in SPECIES],
)
def test_model_beats_baseline_in_each_segment(
    model: Pipeline,
    baseline: DummyClassifier,
    datasets: Datasets,
    column: str,
    value: str,
) -> None:
    _, test_data = datasets
    # o segmento como o modelo o vê: depois da limpeza, com o porte normalizado
    cleaned = model.named_steps["cleaning"].transform(test_data)
    segment = test_data[cleaned[column] == value]
    gain = evaluate(model, segment)["roc_auc"] - evaluate(baseline, segment)["roc_auc"]
    assert gain >= MIN_AUC_GAIN


def test_small_size_is_not_less_likely_than_large(
    model: Pipeline, make_listings: ListingFactory
) -> None:
    listings = make_listings({"porte": "Pequeno"}, {"porte": "Grande"})
    small, large = model.predict_proba(listings)[:, 1]
    assert small >= large


def test_name_does_not_change_the_prediction(
    model: Pipeline, make_listings: ListingFactory
) -> None:
    listings = make_listings({"nome": "Rex"}, {"nome": "Bob"})
    rex, bob = model.predict_proba(listings)[:, 1]
    assert rex == bob
