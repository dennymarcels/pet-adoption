"""Testes do registro das avaliações, da regra de seleção e da promoção."""

from collections.abc import Callable
from pathlib import Path

import mlflow
import pandas as pd
import pytest
from conftest import EXPERIMENTS, ListingFactory
from dvc_data.hashfile.hash import file_md5 as dvc_md5
from mlflow import MlflowClient
from mlflow.models import infer_signature
from sklearn.dummy import DummyClassifier

from pet_adoption import __version__
from pet_adoption.config import (
    DummySettings,
    ExperimentSettings,
    SelectionSettings,
    get_settings,
    load_experiment,
)
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.models.persist import file_sha256, save_experiment, save_model
from pet_adoption.models.registry import (
    Promotion,
    challenger_wins,
    file_md5,
    log_evaluation,
    promote,
)
from pet_adoption.models.train import train

# a regra do projeto com 3 dobras, para os dados pequenos da fábrica
SELECTION = SelectionSettings(metric="roc_auc", folds=3, seed=42)

ROOT = Path(__file__).parents[2]


def test_file_md5_is_the_hash_of_dvc() -> None:
    # o hash do mesmo arquivo pela função do próprio DVC, e não pelo ponteiro da
    # extração, que muda a cada lote ingerido
    listings = ROOT / "tests/characterization/fixtures/listings.csv"

    assert file_md5(listings) == dvc_md5(str(listings))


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
    model_path, data_path = tmp_path / "model.skops", tmp_path / "raw.csv"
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
        logged_model.predict_proba(data[INPUT_COLUMNS])
        == model.predict_proba(data[INPUT_COLUMNS])
    ).all()
    # a versão registrada leva o hash do arquivo guardado e a versão do pacote
    (stored,) = (tmp_path / "pet-adoption").rglob("model.skops")
    tags = MlflowClient(mlflow_uri).get_model_version("pet-adoption", "1").tags
    assert tags["model_sha256"] == file_sha256(stored)
    assert tags["package_version"] == __version__


def folds(*values: tuple[float, float]) -> list[dict[str, float]]:
    """As métricas de cada dobra, a partir dos pares (ROC AUC, Brier)."""
    return [{"roc_auc": auc, "brier": brier} for auc, brier in values]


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
    model_path, data_path = tmp_path / "model.skops", tmp_path / "raw.csv"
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
        logged_model.predict_proba(data[INPUT_COLUMNS])
        == model.predict_proba(data[INPUT_COLUMNS])
    ).all()


@pytest.mark.parametrize(
    ("challenger", "champion", "wins"),
    [
        # a média supera a do campeão por mais de um desvio padrão
        (folds((0.80, 0.20), (0.82, 0.20)), folds((0.70, 0.18), (0.72, 0.18)), True),
        # a média fica abaixo por mais de um desvio padrão
        (folds((0.70, 0.18), (0.72, 0.18)), folds((0.80, 0.20), (0.82, 0.20)), False),
        # dentro de um desvio padrão: decide o Brier menor
        (folds((0.74, 0.17), (0.78, 0.17)), folds((0.75, 0.18), (0.77, 0.18)), True),
        (folds((0.74, 0.19), (0.78, 0.19)), folds((0.75, 0.18), (0.77, 0.18)), False),
        # o empate: o campeão fica
        (folds((0.75, 0.18), (0.77, 0.18)), folds((0.75, 0.18), (0.77, 0.18)), False),
    ],
    ids=["better", "worse", "tie-lower-brier", "tie-higher-brier", "same"],
)
def test_challenger_wins_follows_the_selection_rule(
    challenger: list[dict[str, float]], champion: list[dict[str, float]], wins: bool
) -> None:
    assert challenger_wins(challenger, champion, "roc_auc") is wins


@pytest.fixture
def register_version(
    separable_data: pd.DataFrame, mlflow_uri: str, tmp_path: Path
) -> Callable[[ExperimentSettings], None]:
    """Registra uma versão nova do modelo de um experimento, como `@challenger`."""

    def register(experiment: ExperimentSettings) -> None:
        model = train(separable_data, experiment)
        model_path = tmp_path / experiment.model.name / "model.skops"
        save_model(model, model_path)
        save_experiment(experiment, model_path.with_suffix(".yaml"))
        log_evaluation(
            get_settings().mlflow,
            model,
            {"roc_auc": 0.5},
            separable_data,
            model_path=model_path,
            data_path=model_path,
        )

    return register


DUMMY = ExperimentSettings(seed=42, model=DummySettings(name="dummy", strategy="prior"))


@pytest.mark.slow
def test_first_challenger_is_promoted_without_champion(
    experiment: ExperimentSettings,
    register_version: Callable[[ExperimentSettings], None],
    separable_data: pd.DataFrame,
) -> None:
    register_version(experiment)

    result = promote(get_settings().mlflow, SELECTION, separable_data)

    assert result == Promotion(challenger="1", champion=None, promoted=True)
    champion = mlflow.sklearn.load_model("models:/pet-adoption@champion")
    assert champion.named_steps["model"].__class__.__name__ == "LogisticRegression"


@pytest.mark.slow
def test_better_challenger_replaces_the_champion(
    experiment: ExperimentSettings,
    register_version: Callable[[ExperimentSettings], None],
    separable_data: pd.DataFrame,
    mlflow_uri: str,
) -> None:
    settings = get_settings().mlflow
    register_version(DUMMY)
    promote(settings, SELECTION, separable_data)
    register_version(experiment)

    result = promote(settings, SELECTION, separable_data)

    assert result == Promotion(challenger="2", champion="1", promoted=True)
    client = MlflowClient(mlflow_uri)
    assert (
        str(client.get_model_version_by_alias("pet-adoption", "champion").version)
        == "2"
    )
    assert client.get_model_version("pet-adoption", "2").tags["promotion"] == "promoted"


@pytest.mark.slow
def test_worse_challenger_is_rejected(
    experiment: ExperimentSettings,
    register_version: Callable[[ExperimentSettings], None],
    separable_data: pd.DataFrame,
    mlflow_uri: str,
) -> None:
    settings = get_settings().mlflow
    register_version(experiment)
    promote(settings, SELECTION, separable_data)
    register_version(DUMMY)

    result = promote(settings, SELECTION, separable_data)

    assert result == Promotion(challenger="2", champion="1", promoted=False)
    client = MlflowClient(mlflow_uri)
    assert (
        str(client.get_model_version_by_alias("pet-adoption", "champion").version)
        == "1"
    )
    assert client.get_model_version("pet-adoption", "2").tags["promotion"] == "rejected"


@pytest.mark.slow
def test_challenger_with_another_input_replaces_the_champion(
    experiment: ExperimentSettings,
    register_version: Callable[[ExperimentSettings], None],
    separable_data: pd.DataFrame,
    mlflow_uri: str,
) -> None:
    settings = get_settings().mlflow
    # um campeão que recebia outra entrada: só a idade, já tratada
    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment("pet-adoption")
    features = separable_data[["idade_meses"]]
    with mlflow.start_run():
        mlflow.sklearn.log_model(
            DummyClassifier().fit(features, separable_data["alvo"]),
            name="model",
            signature=infer_signature(features),
            registered_model_name="pet-adoption",
        )
    MlflowClient(mlflow_uri).set_registered_model_alias("pet-adoption", "champion", "1")
    register_version(experiment)

    result = promote(settings, SELECTION, separable_data)

    assert result == Promotion("2", "1", promoted=True, contract_changed=True)
    client = MlflowClient(mlflow_uri)
    assert (
        str(client.get_model_version_by_alias("pet-adoption", "champion").version)
        == "2"
    )
    assert client.get_model_version("pet-adoption", "2").tags["promotion"] == "contract"


@pytest.mark.slow
def test_the_same_experiment_retrained_replaces_the_champion(
    experiment: ExperimentSettings,
    register_version: Callable[[ExperimentSettings], None],
    separable_data: pd.DataFrame,
    mlflow_uri: str,
) -> None:
    settings = get_settings().mlflow
    register_version(experiment)
    promote(settings, SELECTION, separable_data)
    register_version(experiment)

    result = promote(settings, SELECTION, separable_data)

    assert result == Promotion("2", "1", promoted=True, retrained=True)
    client = MlflowClient(mlflow_uri)
    assert (
        str(client.get_model_version_by_alias("pet-adoption", "champion").version)
        == "2"
    )
    assert (
        client.get_model_version("pet-adoption", "2").tags["promotion"] == "retrained"
    )


@pytest.mark.slow
def test_champion_is_not_compared_with_itself(
    experiment: ExperimentSettings,
    register_version: Callable[[ExperimentSettings], None],
    separable_data: pd.DataFrame,
) -> None:
    settings = get_settings().mlflow
    register_version(experiment)
    promote(settings, SELECTION, separable_data)

    result = promote(settings, SELECTION, separable_data)

    assert result == Promotion(challenger="1", champion="1", promoted=False)
