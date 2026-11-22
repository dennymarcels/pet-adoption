"""Testes do registro das avaliações no MLflow."""

from pathlib import Path

import mlflow
import pytest
import yaml
from conftest import EXPERIMENTS, ListingFactory
from mlflow import MlflowClient

from pet_adoption.config import ExperimentSettings, get_settings, load_experiment
from pet_adoption.features.columns import FEATURES
from pet_adoption.models.persist import save_experiment, save_model
from pet_adoption.models.registry import file_md5, log_evaluation
from pet_adoption.models.train import train

ROOT = Path(__file__).parents[2]


def test_file_md5_is_the_hash_of_dvc() -> None:
    # a cópia dos dados brutos nas fixtures tem o mesmo conteúdo do arquivo do DVC
    dvc_file = yaml.safe_load((ROOT / "data/raw/pets_adoption_br.csv.dvc").read_text())
    copy = ROOT / "tests/characterization/fixtures/listings.csv"

    assert file_md5(copy) == dvc_file["outs"][0]["md5"]


@pytest.mark.slow
def test_log_evaluation_records_the_run_and_the_model(
    experiment: ExperimentSettings,
    make_prepared_data: ListingFactory,
    mlflow_uri: str,
    tmp_path: Path,
) -> None:
    data = make_prepared_data(
        *[{"adotado_rapido": "Sim"}] * 4, *[{"adotado_rapido": "Nao"}] * 4
    )
    model = train(data, experiment)
    model_path, data_path = tmp_path / "model.joblib", tmp_path / "raw.csv"
    save_model(model, model_path)
    save_experiment(experiment, model_path.with_suffix(".yaml"))
    data_path.write_text("id_pet\nP00001\n")
    metrics = {"roc_auc": 0.7, "average_precision": 0.6, "brier": 0.2}

    run_id = log_evaluation(
        get_settings().mlflow,
        model,
        metrics,
        data,
        model_path=model_path,
        data_path=data_path,
    )

    run = MlflowClient(mlflow_uri).get_run(run_id)
    assert run.data.params == {
        "seed": "42",
        "model.name": "logistic_regression",
        "model.C": "1.0",
        "model.max_iter": "2000",
    }
    assert run.data.metrics == metrics
    assert run.data.tags["data_md5"] == file_md5(data_path)
    assert run.data.tags["model_md5"] == file_md5(model_path)
    artifacts = MlflowClient(mlflow_uri).list_artifacts(run_id)
    assert [artifact.path for artifact in artifacts] == ["model.yaml"]
    logged_model = mlflow.sklearn.load_model(f"runs:/{run_id}/model")
    assert (
        logged_model.predict_proba(data[FEATURES])
        == model.predict_proba(data[FEATURES])
    ).all()


@pytest.mark.slow
@pytest.mark.parametrize(
    "path", sorted(EXPERIMENTS.glob("*.yaml")), ids=lambda path: path.stem
)
def test_log_evaluation_records_the_model_of_each_experiment(
    path: Path,
    make_prepared_data: ListingFactory,
    mlflow_uri: str,
    tmp_path: Path,
) -> None:
    data = make_prepared_data(
        *[{"adotado_rapido": "Sim"}] * 4, *[{"adotado_rapido": "Nao"}] * 4
    )
    experiment = load_experiment(path)
    model = train(data, experiment)
    model_path, data_path = tmp_path / "model.joblib", tmp_path / "raw.csv"
    save_model(model, model_path)
    save_experiment(experiment, model_path.with_suffix(".yaml"))
    data_path.write_text("id_pet\nP00001\n")

    run_id = log_evaluation(
        get_settings().mlflow,
        model,
        {"roc_auc": 0.7},
        data,
        model_path=model_path,
        data_path=data_path,
    )

    logged_model = mlflow.sklearn.load_model(f"runs:/{run_id}/model")
    assert (
        logged_model.predict_proba(data[FEATURES])
        == model.predict_proba(data[FEATURES])
    ).all()
