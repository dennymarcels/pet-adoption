"""Testes de ponta a ponta dos comandos de treino, de avaliação e de predição."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import EXPERIMENTS, ListingFactory
from pytest_mock import MockerFixture
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from typer.testing import CliRunner

from pet_adoption import __version__
from pet_adoption.cli import app, prepare_data
from pet_adoption.config import load_experiment
from pet_adoption.features.columns import FEATURES
from pet_adoption.models.persist import load_model

pytestmark = pytest.mark.integration


@pytest.fixture
def data_path(
    make_listings: ListingFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Path:
    """Um CSV com 50 anúncios, 40 adotados rápido: o bastante para treinar e avaliar."""
    monkeypatch.setenv(
        "PET_ADOPTION_PATHS__QUARANTINE", str(tmp_path / "quarantine.csv")
    )
    path = tmp_path / "listings.csv"
    make_listings(
        *[{"adotado_rapido": "Sim"}] * 40, *[{"adotado_rapido": "Nao"}] * 10
    ).to_csv(path, index=False)
    return path


def test_train_saves_a_model_that_evaluate_uses(
    data_path: Path, tmp_path: Path
) -> None:
    model_path = tmp_path / "model.joblib"
    options = ["--data-path", str(data_path), "--model-path", str(model_path)]

    train = CliRunner().invoke(app, ["train", *options])
    evaluate = CliRunner().invoke(app, ["evaluate", *options])

    assert train.exit_code == 0
    assert isinstance(load_model(model_path), Pipeline)
    assert evaluate.exit_code == 0
    for metric in ("roc_auc", "average_precision", "brier"):
        assert f"{metric}:" in evaluate.stdout


def test_train_uses_the_chosen_experiment(data_path: Path, tmp_path: Path) -> None:
    model_path = tmp_path / "model.joblib"

    result = CliRunner().invoke(
        app,
        [
            "train",
            "--data-path",
            str(data_path),
            "--model-path",
            str(model_path),
            "--experiment-path",
            str(EXPERIMENTS / "random_forest.yaml"),
        ],
    )

    assert result.exit_code == 0
    estimator = load_model(model_path).named_steps["model"]
    assert isinstance(estimator, RandomForestClassifier)


def test_train_saves_the_experiment_and_repeats_from_it(
    data_path: Path, tmp_path: Path
) -> None:
    first_path, second_path = tmp_path / "first.joblib", tmp_path / "second.joblib"
    options = ["--data-path", str(data_path)]
    experiment_path = str(EXPERIMENTS / "random_forest.yaml")

    first = CliRunner().invoke(
        app,
        ["train", *options, "--model-path", str(first_path)]
        + ["--experiment-path", experiment_path, "--set", "model.n_estimators=50"],
    )
    second = CliRunner().invoke(
        app,
        ["train", *options, "--model-path", str(second_path)]
        + ["--experiment-path", str(first_path.with_suffix(".yaml"))],
    )

    assert first.exit_code == 0
    assert second.exit_code == 0
    record = load_experiment(first_path.with_suffix(".yaml"))
    assert record.model.model_dump()["n_estimators"] == 50
    data = prepare_data(data_path, tmp_path / "quarantine.csv")[FEATURES]
    first_model, second_model = load_model(first_path), load_model(second_path)
    assert (first_model.predict_proba(data) == second_model.predict_proba(data)).all()


def test_predict_writes_the_model_probabilities(
    mocker: MockerFixture, make_listings: ListingFactory, tmp_path: Path
) -> None:
    model = mocker.Mock()
    model.predict_proba.return_value = np.array([[0.3, 0.7], [0.9, 0.1]])
    load_model_mock = mocker.patch("pet_adoption.cli.load_model", return_value=model)
    input_path, output_path = tmp_path / "listings.csv", tmp_path / "predictions.csv"
    make_listings({"nome": "Rex"}, {"nome": None}).to_csv(input_path, index=False)

    result = CliRunner().invoke(
        app,
        ["predict", str(input_path), str(output_path), "--model-path", "model.joblib"],
    )

    assert result.exit_code == 0
    load_model_mock.assert_called_once_with(Path("model.joblib"))
    predictions = pd.read_csv(output_path)
    assert predictions["id_pet"].tolist() == ["P00001", "P00002"]
    assert predictions["proba"].tolist() == [0.7, 0.1]


def test_version_option_shows_the_installed_version() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout == f"pet-adoption {__version__}\n"
