"""Testes da busca de hiperparâmetros."""

import logging
from pathlib import Path

import mlflow
import optuna
import pandas as pd
import pytest
from conftest import ListingFactory
from mlflow import MlflowClient
from mlflow.entities import Run
from pytest_mock import MockerFixture

from pet_adoption.config import (
    SelectionSettings,
    TuningSettings,
    get_settings,
    load_experiment,
)
from pet_adoption.features.columns import INPUT_COLUMNS, TARGET
from pet_adoption.models.persist import save_experiment, save_model
from pet_adoption.models.registry import log_evaluation
from pet_adoption.models.train import build_model
from pet_adoption.models.tune import suggest_experiment, tune

SELECTION = SelectionSettings(metric="roc_auc", folds=3, seed=42)
ALGORITHMS = TuningSettings().models


def tuning_settings(tmp_path: Path, trials: int) -> TuningSettings:
    """A busca entre 2 algoritmos, com o estudo e a saída na pasta do teste."""
    return TuningSettings(
        models=["logistic_regression", "svm"],
        trials=trials,
        seed=42,
        study="test",
        storage=tmp_path / "optuna.db",
        output=tmp_path / "tuned.yaml",
    )


def tuning_runs(mlflow_uri: str) -> list[Run]:
    """As execuções do experimento das buscas."""
    client = MlflowClient(mlflow_uri)
    experiment = client.get_experiment_by_name("pet-adoption-tuning")
    assert experiment is not None
    return list(client.search_runs([experiment.experiment_id]))


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_each_search_space_gives_a_trainable_experiment(
    algorithm: str, make_prepared_data: ListingFactory
) -> None:
    # anúncios a mais que o maior número de vizinhos do espaço do KNN
    data = make_prepared_data(
        *[{"porte": "Pequeno", "adotado_rapido": "Sim"}] * 60,
        *[{"porte": "Grande", "adotado_rapido": "Nao"}] * 60,
    )
    study = optuna.create_study()
    study.enqueue_trial({"model": algorithm})

    experiment = suggest_experiment(study.ask(), TuningSettings())

    assert experiment.model.name == algorithm
    model = build_model(experiment).fit(data[INPUT_COLUMNS], data[TARGET])
    assert model.predict_proba(data[INPUT_COLUMNS]).shape == (120, 2)


@pytest.mark.slow
@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_each_search_space_gives_a_model_that_mlflow_records(
    algorithm: str,
    make_prepared_data: ListingFactory,
    mlflow_uri: str,
    tmp_path: Path,
) -> None:
    data = make_prepared_data(
        *[{"porte": "Pequeno", "adotado_rapido": "Sim"}] * 60,
        *[{"porte": "Grande", "adotado_rapido": "Nao"}] * 60,
    )
    study = optuna.create_study()
    study.enqueue_trial({"model": algorithm})
    experiment = suggest_experiment(study.ask(), TuningSettings())
    model = build_model(experiment).fit(data[INPUT_COLUMNS], data[TARGET])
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


@pytest.mark.slow
def test_tune_records_each_trial_and_saves_the_best(
    separable_data: pd.DataFrame, mlflow_uri: str, tmp_path: Path
) -> None:
    tuning = tuning_settings(tmp_path, trials=4)

    best = tune(get_settings().mlflow, tuning, SELECTION, separable_data)

    assert load_experiment(tuning.output).model_dump() == best.model_dump()
    runs = tuning_runs(mlflow_uri)
    (parent,) = [run for run in runs if "mlflow.parentRunId" not in run.data.tags]
    children = [run for run in runs if "mlflow.parentRunId" in run.data.tags]
    assert len(children) == 4
    assert {run.data.tags["mlflow.parentRunId"] for run in children} == {
        parent.info.run_id
    }
    assert parent.data.params["best.model.name"] == best.model.name
    # os registros do Optuna passam pelos do projeto
    assert logging.getLogger("optuna").propagate


@pytest.mark.slow
def test_pruned_trials_are_recorded_with_their_state(
    mocker: MockerFixture,
    separable_data: pd.DataFrame,
    mlflow_uri: str,
    tmp_path: Path,
) -> None:
    # a 2ª tentativa é podada na 1ª dobra
    mocker.patch.object(
        optuna.trial.Trial,
        "should_prune",
        autospec=True,
        side_effect=lambda trial: trial.number == 1,
    )
    tuning = tuning_settings(tmp_path, trials=3)

    tune(get_settings().mlflow, tuning, SELECTION, separable_data)

    study = optuna.load_study(study_name="test", storage=f"sqlite:///{tuning.storage}")
    assert study.trials[1].state == optuna.trial.TrialState.PRUNED
    (pruned,) = [
        run for run in tuning_runs(mlflow_uri) if run.data.tags.get("state") == "pruned"
    ]
    assert pruned.info.run_name == "trial-1"


@pytest.mark.slow
def test_resumed_study_completes_the_missing_trials(
    separable_data: pd.DataFrame, mlflow_uri: str, tmp_path: Path
) -> None:
    settings = get_settings().mlflow
    tune(settings, tuning_settings(tmp_path, trials=2), SELECTION, separable_data)

    tune(settings, tuning_settings(tmp_path, trials=3), SELECTION, separable_data)

    study = optuna.load_study(
        study_name="test", storage=f"sqlite:///{tmp_path}/optuna.db"
    )
    assert len(study.trials) == 3
