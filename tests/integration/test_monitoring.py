"""Testes do monitoramento, com o MLflow e o banco das predições, e do `monitor`."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import mlflow
import numpy as np
import pandas as pd
import pytest
from conftest import ListingFactory
from generate_batch import generate
from mlflow import MlflowClient
from typer.testing import CliRunner

from pet_adoption.cli import app
from pet_adoption.config import (
    ExperimentSettings,
    MonitoringSettings,
    get_settings,
)
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.models.persist import save_experiment, save_model
from pet_adoption.models.registry import log_evaluation
from pet_adoption.models.train import train
from pet_adoption.monitoring import RETRAIN_REQUESTED
from pet_adoption.monitoring.history import (
    Champion,
    describe,
    load_champion,
    log_monitoring,
    monitor_window,
)
from pet_adoption.monitoring.predictions import PredictionLog, create_prediction_log

pytestmark = pytest.mark.integration


@pytest.fixture
def prediction_log(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> PredictionLog:
    """O banco das predições, um SQLite com a tabela, também na configuração."""
    url = f"sqlite:///{tmp_path / 'predictions.db'}"
    monkeypatch.setenv("PET_ADOPTION_PREDICTIONS__DATABASE_URL", url)
    get_settings.cache_clear()
    prediction_log = create_prediction_log(get_settings().predictions)
    assert prediction_log is not None
    prediction_log.create_table()
    return prediction_log


def listings(n: int, seed: int, first_id: int) -> pd.DataFrame:
    """Anúncios do gerador, sem os erros de cadastro, com a probabilidade."""
    data = generate(n, seed=seed, first_id=first_id, dirt_multiplier=0)
    return data.assign(probabilidade=np.random.default_rng(seed).uniform(size=n))


def record(prediction_log: PredictionLog, data: pd.DataFrame, version: str) -> None:
    """Grava as predições dos anúncios, como a API, feitas por uma versão."""
    probabilities = data["probabilidade"].to_numpy()
    prediction_log.record(
        data["id_pet"].tolist(),
        data[INPUT_COLUMNS],
        probabilities,
        (probabilities >= 0.5).tolist(),
        version,
    )


def last_window() -> tuple[datetime, datetime]:
    """A última hora, até agora."""
    now = datetime.now(UTC)
    return now - timedelta(hours=1), now + timedelta(seconds=1)


RULES: dict[str, Any] = {
    "min_listings": 100,
    "min_labeled": 100,
    "segments": ["porte"],
}


@pytest.fixture
def champion_with_reference(
    experiment: ExperimentSettings,
    make_prepared_data: ListingFactory,
    mlflow_uri: str,
    tmp_path: Path,
) -> pd.DataFrame:
    """Um modelo avaliado com a referência e promovido a `@champion`.

    Returns:
        A referência gravada.
    """
    data = make_prepared_data(
        *[{"porte": "Pequeno", "adotado_rapido": "Sim"}] * 15,
        *[{"porte": "Grande", "adotado_rapido": "Nao"}] * 15,
    )
    model = train(data, experiment)
    model_path = tmp_path / "model.skops"
    save_model(model, model_path)
    save_experiment(experiment, model_path.with_suffix(".yaml"))
    reference = data[INPUT_COLUMNS].assign(
        probabilidade=model.predict_proba(data[INPUT_COLUMNS])[:, 1]
    )
    log_evaluation(
        get_settings().mlflow,
        model,
        {"roc_auc": 0.7},
        data,
        model_path=model_path,
        data_path=model_path,
        reference=reference,
    )
    MlflowClient(mlflow_uri).set_registered_model_alias("pet-adoption", "champion", "1")
    return reference


@pytest.mark.slow
def test_the_champion_comes_with_the_reference_of_its_evaluation(
    champion_with_reference: pd.DataFrame,
) -> None:
    champion = load_champion(get_settings().mlflow)

    assert (champion.version, champion.roc_auc) == ("1", 0.7)
    assert champion.reference is not None
    pd.testing.assert_frame_equal(
        champion.reference, champion_with_reference, check_dtype=False
    )


@pytest.mark.slow
@pytest.mark.usefixtures("champion")
def test_a_champion_evaluated_before_the_monitoring_has_no_reference() -> None:
    champion = load_champion(get_settings().mlflow)

    assert champion.version == "1"
    assert champion.reference is None


def test_only_the_predictions_of_the_champion_are_compared(
    prediction_log: PredictionLog,
) -> None:
    reference = listings(1000, seed=1, first_id=10000)
    current = listings(400, seed=2, first_id=20000)
    record(prediction_log, current, "3")
    record(prediction_log, listings(50, seed=3, first_id=30000), "2")
    champion = Champion("3", 0.76, reference)
    # metade do lote chega com o rótulo, mais um anúncio que a API não previu
    labels = pd.concat([current.iloc[:200], listings(1, seed=4, first_id=40000)]).loc[
        :, ["id_pet", "adotado_rapido"]
    ]

    result = monitor_window(
        prediction_log, champion, MonitoringSettings(**RULES), last_window(), labels
    )

    assert result.other_versions == 50
    overall = result.monitoring.checks[0]
    assert (overall.listings, overall.labeled) == (400, 200)
    assert overall.drift_share is not None
    # as probabilidades são sorteadas: a ROC AUC realizada fica longe da esperada
    assert overall.roc_auc is not None
    assert result.monitoring.retrain


def test_without_the_reference_the_monitoring_asks_for_retraining(
    prediction_log: PredictionLog,
) -> None:
    record(prediction_log, listings(400, seed=2, first_id=20000), "1")

    result = monitor_window(
        prediction_log,
        Champion("1", 0.76, None),
        MonitoringSettings(**RULES),
        last_window(),
        None,
    )

    assert result.monitoring.reasons == [
        "a versão 1 não tem a referência (reference.csv): o retreino a grava"
    ]
    assert result.monitoring.checks[0].drift_share is None


def test_the_monitoring_is_logged_with_the_measures_and_the_reports(
    prediction_log: PredictionLog, mlflow_uri: str
) -> None:
    current = listings(400, seed=2, first_id=20000)
    record(prediction_log, current, "3")
    champion = Champion("3", 0.76, listings(1000, seed=1, first_id=10000))
    window = last_window()
    labels = current[["id_pet", "adotado_rapido"]]
    result = monitor_window(
        prediction_log, champion, MonitoringSettings(**RULES), window, labels
    )

    run_id = log_monitoring(get_settings().mlflow, result, champion, window, "lote.csv")

    run = MlflowClient(mlflow_uri).get_run(run_id)
    assert run.data.metrics["listings"] == 400
    assert run.data.metrics["labeled"] == 400
    assert "drift_share.porte.Medio" in run.data.metrics
    assert "roc_auc" in run.data.metrics
    assert run.data.tags["model_version"] == "3"
    assert run.data.tags["labels"] == "lote.csv"
    assert run.data.tags["retrain"] == str(result.monitoring.retrain).lower()
    artifacts = {item.path for item in MlflowClient(mlflow_uri).list_artifacts(run_id)}
    assert artifacts == {"summary.json", "drift.html", "performance.html"}
    summary = json.loads(mlflow.artifacts.load_text(f"runs:/{run_id}/summary.json"))
    assert summary["reasons"] == result.monitoring.reasons
    assert [check["scope"] for check in summary["checks"]][0] == "geral"


def test_the_description_has_a_line_per_scope(prediction_log: PredictionLog) -> None:
    current = listings(150, seed=2, first_id=20000)
    record(prediction_log, current, "3")
    champion = Champion("3", 0.76, listings(1000, seed=1, first_id=10000))
    rules = MonitoringSettings(**RULES)
    labels = current[["id_pet", "adotado_rapido"]]
    result = monitor_window(prediction_log, champion, rules, last_window(), labels)

    lines = describe(result, champion, last_window(), rules)

    assert lines[0] == "O modelo em produção: versão 3, ROC AUC de 0.760 no teste."
    assert lines[2].startswith("geral: 150 predições; 150 com o rótulo; colunas com")
    assert "; ROC AUC realizada de " in lines[2]
    # cada porte tem menos anúncios que o mínimo
    assert all("drift não medido (mínimo de 100)" in line for line in lines[3:])


def test_without_the_reference_the_description_does_not_blame_the_minimum(
    prediction_log: PredictionLog,
) -> None:
    current = listings(150, seed=2, first_id=20000)
    record(prediction_log, current, "3")
    champion = Champion("3", 0.76, None)
    rules = MonitoringSettings(**RULES)
    result = monitor_window(prediction_log, champion, rules, last_window(), None)

    lines = describe(result, champion, last_window(), rules)

    assert lines[2] == "geral: 150 predições; 0 com o rótulo; drift não medido."


def test_monitor_needs_the_prediction_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PET_ADOPTION_PREDICTIONS__DATABASE_URL", raising=False)
    get_settings.cache_clear()

    result = CliRunner().invoke(app, ["monitor"])

    assert result.exit_code == 2
    assert "PET_ADOPTION_PREDICTIONS__DATABASE_URL" in result.output


@pytest.mark.slow
@pytest.mark.usefixtures("champion")
def test_monitor_asks_for_retraining_a_champion_without_the_reference(
    prediction_log: PredictionLog, mlflow_uri: str
) -> None:
    result = CliRunner().invoke(app, ["monitor"])

    assert result.exit_code == 0
    assert f"{RETRAIN_REQUESTED}: a versão 1 não tem a referência" in result.stdout
    client = MlflowClient(mlflow_uri)
    experiment = client.get_experiment_by_name("pet-adoption-monitoring")
    assert experiment is not None
    (run,) = client.search_runs([experiment.experiment_id])
    assert run.data.tags["retrain"] == "true"


@pytest.mark.slow
@pytest.mark.usefixtures("champion_with_reference")
def test_monitor_compares_the_predictions_with_the_labels(
    prediction_log: PredictionLog, tmp_path: Path
) -> None:
    batch = listings(30, seed=2, first_id=20000)
    record(prediction_log, batch, "1")
    labels_path = tmp_path / "batch.csv"
    batch.drop(columns="probabilidade").to_csv(labels_path, index=False)

    result = CliRunner().invoke(app, ["monitor", "--labels", str(labels_path)])

    assert result.exit_code == 0
    assert "geral: 30 predições; 30 com o rótulo; drift não medido" in result.stdout
    assert "Nenhum retreino: a evidência não passa dos limiares." in result.stdout


def test_monitor_rejects_an_empty_window() -> None:
    result = CliRunner().invoke(app, ["monitor", "--window-days", "0"])

    assert result.exit_code == 2


@pytest.mark.slow
@pytest.mark.usefixtures("champion_with_reference", "prediction_log")
def test_monitor_takes_the_window_from_the_option() -> None:
    result = CliRunner().invoke(app, ["monitor", "--window-days", "30"])

    start = (datetime.now(UTC) - timedelta(days=30)).strftime("%Y-%m-%d")
    assert result.exit_code == 0
    assert f"A janela: de {start}" in result.stdout
