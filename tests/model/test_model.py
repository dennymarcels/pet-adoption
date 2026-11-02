"""Testes do modelo treinado: rodam depois do treino, sobre o modelo gravado."""

import pandas as pd
import pytest
from conftest import ListingFactory
from sklearn.dummy import DummyClassifier
from sklearn.pipeline import Pipeline

from pet_adoption.cli import prepare_data
from pet_adoption.config import get_settings
from pet_adoption.data.domain import SIZES, SPECIES
from pet_adoption.data.split import split
from pet_adoption.features.columns import FEATURES, TARGET
from pet_adoption.models.evaluate import evaluate
from pet_adoption.models.persist import load_model
from pet_adoption.models.predict import predict_proba

pytestmark = pytest.mark.model

# quanto a ROC AUC do modelo precisa superar a da referência; a folga evita um
# teste que passa ou falha por um fio
MIN_AUC_GAIN = 0.15

Datasets = tuple[pd.DataFrame, pd.DataFrame]


@pytest.fixture(scope="module")
def model() -> Pipeline:
    """O modelo gravado pelo comando de treino; sem ele, os testes são pulados."""
    path = get_settings().paths.model
    if not path.exists():
        pytest.skip(f"Modelo não encontrado em {path}: rode `just train` antes")
    return load_model(path)


@pytest.fixture(scope="module")
def datasets(tmp_path_factory: pytest.TempPathFactory) -> Datasets:
    """O treino e o teste da base real, com a mesma separação do treino."""
    quarantine_path = tmp_path_factory.mktemp("quarantine") / "quarantine.csv"
    return split(prepare_data(get_settings().paths.data, quarantine_path))


@pytest.fixture(scope="module")
def baseline(datasets: Datasets) -> DummyClassifier:
    """A referência: um modelo que prevê sempre a classe mais frequente."""
    train_data, _ = datasets
    return DummyClassifier(strategy="most_frequent").fit(
        train_data[FEATURES], train_data[TARGET]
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
    segment = test_data[test_data[column] == value]
    gain = evaluate(model, segment)["roc_auc"] - evaluate(baseline, segment)["roc_auc"]
    assert gain >= MIN_AUC_GAIN


def test_small_size_is_not_less_likely_than_large(
    model: Pipeline, make_listings: ListingFactory
) -> None:
    listings = make_listings({"porte": "Pequeno"}, {"porte": "Grande"})
    small, large = predict_proba(model, listings)
    assert small >= large


def test_name_does_not_change_the_prediction(
    model: Pipeline, make_listings: ListingFactory
) -> None:
    listings = make_listings({"nome": "Rex"}, {"nome": "Bob"})
    rex, bob = predict_proba(model, listings)
    assert rex == bob
