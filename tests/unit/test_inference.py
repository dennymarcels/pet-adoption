"""Testes da interface de inferência: o modelo do registro, conferido pelo hash."""

from pathlib import Path

import pandas as pd
import pytest
from conftest import ListingFactory
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
from sklearn.pipeline import Pipeline

from pet_adoption.config import ExperimentSettings, get_settings
from pet_adoption.models.persist import save_experiment, save_model
from pet_adoption.models.registry import log_evaluation
from pet_adoption.models.train import train
from pet_adoption.serving.inference import ModelIntegrityError, load_inference_model

pytestmark = pytest.mark.slow


@pytest.fixture
def registered(
    experiment: ExperimentSettings,
    make_prepared_data: ListingFactory,
    mlflow_uri: str,
    tmp_path: Path,
) -> tuple[Pipeline, pd.DataFrame]:
    """Um modelo registrado pela etapa `evaluate`, com o alias `@challenger`."""
    data = make_prepared_data(
        *[{"adotado_rapido": "Sim"}] * 4, *[{"adotado_rapido": "Nao", "nome": None}] * 4
    )
    model = train(data, experiment)
    model_path = tmp_path / "model.skops"
    save_model(model, model_path)
    save_experiment(experiment, model_path.with_suffix(".yaml"))
    log_evaluation(
        get_settings().mlflow,
        model,
        {"roc_auc": 0.7},
        data,
        model_path=model_path,
        data_path=model_path,
    )
    return model, data


def test_model_from_the_registry_predicts_like_the_trained_one(
    registered: tuple[Pipeline, pd.DataFrame], mlflow_uri: str
) -> None:
    model, data = registered

    loaded = load_inference_model(mlflow_uri, "pet-adoption", alias="challenger")

    assert (loaded.name, loaded.version) == ("pet-adoption", "1")
    assert (loaded.predict_proba(data) == model.predict_proba(data)[:, 1]).all()


def test_artifact_changed_after_the_registration_is_rejected(
    registered: tuple[Pipeline, pd.DataFrame], mlflow_uri: str, tmp_path: Path
) -> None:
    # o arquivo do modelo, na pasta de artefatos do servidor do teste
    (stored,) = (tmp_path / "pet-adoption").rglob("model.skops")
    with stored.open("ab") as file:
        file.write(b"0")

    with pytest.raises(ModelIntegrityError, match="não confere com o hash"):
        load_inference_model(mlflow_uri, "pet-adoption", alias="challenger")


def test_version_without_the_hash_is_rejected(
    registered: tuple[Pipeline, pd.DataFrame], mlflow_uri: str
) -> None:
    MlflowClient(mlflow_uri).delete_model_version_tag(
        "pet-adoption", "1", "model_sha256"
    )

    with pytest.raises(ModelIntegrityError, match="não tem o hash"):
        load_inference_model(mlflow_uri, "pet-adoption", alias="challenger")


def test_missing_alias_is_an_error(
    registered: tuple[Pipeline, pd.DataFrame], mlflow_uri: str
) -> None:
    with pytest.raises(MlflowException, match="champion"):
        load_inference_model(mlflow_uri, "pet-adoption")
