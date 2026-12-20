"""Testes de ponta a ponta dos comandos de preparação, treino, avaliação e predição."""

from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import pytest
from conftest import EXPERIMENTS, ListingFactory
from mlflow import MlflowClient
from pytest_mock import MockerFixture
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from typer.testing import CliRunner

import pet_adoption
from pet_adoption import __version__
from pet_adoption.cli import app
from pet_adoption.config import ExperimentSettings, load_experiment
from pet_adoption.data.extract import load_listings
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.models.persist import load_model
from pet_adoption.models.registry import REFERENCE_FILE, Promotion, file_md5

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def output_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Grava os anúncios preparados e a quarentena numa pasta temporária."""
    monkeypatch.setenv("PET_ADOPTION_PATHS__PREPARED", str(tmp_path / "prepared.csv"))
    monkeypatch.setenv(
        "PET_ADOPTION_PATHS__QUARANTINE", str(tmp_path / "quarantine.csv")
    )


@pytest.fixture
def data_path(make_listings: ListingFactory, tmp_path: Path) -> Path:
    """Os anúncios preparados, 50, 40 adotados rápido: o bastante para treinar.

    Os anúncios passam pelo comando `prepare`, como no pipeline.
    """
    raw_path = tmp_path / "raw.csv"
    make_listings(
        *[{"adotado_rapido": "Sim"}] * 40, *[{"adotado_rapido": "Nao"}] * 10
    ).to_csv(raw_path, index=False)
    CliRunner().invoke(app, ["prepare", "--data-path", str(raw_path)])
    return tmp_path / "prepared.csv"


def test_prepare_saves_the_prepared_data_and_the_quarantine(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    raw_path = tmp_path / "raw.csv"
    make_listings(*[{}] * 29, {"tipo": "Papagaio"}).to_csv(raw_path, index=False)

    result = CliRunner().invoke(app, ["prepare", "--data-path", str(raw_path)])

    assert result.exit_code == 0
    prepared = pd.read_csv(tmp_path / "prepared.csv")
    assert len(prepared) == 29
    # os anúncios saem brutos, com o alvo: a limpeza é do modelo
    assert "alvo" in prepared.columns
    assert not {"tem_nome", "tamanho_descricao"} & set(prepared.columns)
    quarantine = pd.read_csv(tmp_path / "quarantine.csv")
    assert quarantine["tipo"].tolist() == ["Papagaio"]


@pytest.mark.slow
@pytest.mark.usefixtures("mlflow_uri")
def test_train_and_evaluate_do_not_write_the_quarantine(
    data_path: Path, tmp_path: Path
) -> None:
    (tmp_path / "quarantine.csv").unlink()
    options = ["--data-path", str(data_path)]
    model_options = ["--model-path", str(tmp_path / "model.skops")]
    raw_options = ["--raw-data-path", str(data_path)]

    train = CliRunner().invoke(app, ["train", *options, *model_options])
    evaluate = CliRunner().invoke(
        app, ["evaluate", *options, *model_options, *raw_options]
    )

    assert train.exit_code == 0
    assert evaluate.exit_code == 0
    assert not (tmp_path / "quarantine.csv").exists()


@pytest.mark.slow
def test_train_saves_a_model_that_evaluate_uses_and_logs(
    data_path: Path, mlflow_uri: str, tmp_path: Path
) -> None:
    model_path = tmp_path / "model.skops"
    options = ["--data-path", str(data_path), "--model-path", str(model_path)]

    train = CliRunner().invoke(app, ["train", *options])
    evaluate = CliRunner().invoke(
        app, ["evaluate", *options, "--raw-data-path", str(data_path)]
    )

    assert train.exit_code == 0
    assert isinstance(load_model(model_path), Pipeline)
    assert evaluate.exit_code == 0
    for metric in ("roc_auc", "average_precision", "brier"):
        assert f"{metric}:" in evaluate.stdout
    client = MlflowClient(mlflow_uri)
    experiment = client.get_experiment_by_name("pet-adoption")
    assert experiment is not None
    (run,) = client.search_runs([experiment.experiment_id])
    assert run.data.tags["model_md5"] == file_md5(model_path)
    # a referência do monitoramento: os anúncios de treino, com a probabilidade
    reference = pd.read_csv(
        mlflow.artifacts.download_artifacts(
            run_id=run.info.run_id,
            artifact_path=REFERENCE_FILE,
            tracking_uri=mlflow_uri,
        )
    )
    assert list(reference.columns) == [*INPUT_COLUMNS, "probabilidade"]
    assert reference["probabilidade"].between(0, 1).all()


def test_train_uses_the_chosen_experiment(data_path: Path, tmp_path: Path) -> None:
    model_path = tmp_path / "model.skops"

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
    first_path, second_path = tmp_path / "first.skops", tmp_path / "second.skops"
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
    data = load_listings(data_path)[INPUT_COLUMNS]
    first_model, second_model = load_model(first_path), load_model(second_path)
    assert (first_model.predict_proba(data) == second_model.predict_proba(data)).all()


@pytest.mark.slow
def test_promote_promotes_the_first_challenger(
    data_path: Path, mlflow_uri: str, tmp_path: Path
) -> None:
    options = ["--data-path", str(data_path)]
    model_options = ["--model-path", str(tmp_path / "model.skops")]
    CliRunner().invoke(app, ["train", *options, *model_options])
    CliRunner().invoke(
        app,
        ["evaluate", *options, *model_options, "--raw-data-path", str(data_path)],
    )

    result = CliRunner().invoke(app, ["promote", *options])

    assert result.exit_code == 0
    assert result.stdout == "Versão 1 promovida a @champion: não havia campeão.\n"


@pytest.mark.parametrize(
    ("promotion", "message"),
    [
        (
            Promotion("2", "1", promoted=True),
            "Versão 2 promovida a @champion, no lugar da versão 1.",
        ),
        (
            Promotion("2", "1", promoted=False),
            "Versão 2 recusada: a versão 1 continua @champion.",
        ),
        (Promotion("1", "1", promoted=False), "A versão 1 já é a @champion."),
        (
            Promotion("2", "1", promoted=True, contract_changed=True),
            "Versão 2 promovida a @champion, no lugar da versão 1: "
            "o contrato de entrada mudou.",
        ),
        (
            Promotion("2", "1", promoted=True, retrained=True),
            "Versão 2 promovida a @champion, no lugar da versão 1: "
            "o mesmo experimento, treinado com os dados mais recentes.",
        ),
    ],
    ids=["promoted", "rejected", "already-champion", "contract", "retrained"],
)
def test_promote_describes_the_decision(
    data_path: Path, mocker: MockerFixture, promotion: Promotion, message: str
) -> None:
    mocker.patch("pet_adoption.cli.promote_model", return_value=promotion)

    result = CliRunner().invoke(app, ["promote", "--data-path", str(data_path)])

    assert result.exit_code == 0
    assert result.stdout == f"{message}\n"


def test_tune_saves_the_best_experiment_where_asked(
    data_path: Path,
    experiment: ExperimentSettings,
    mocker: MockerFixture,
    tmp_path: Path,
) -> None:
    tune_mock = mocker.patch("pet_adoption.cli.tune_model", return_value=experiment)
    output_path = tmp_path / "best.yaml"

    result = CliRunner().invoke(
        app,
        ["tune", "--data-path", str(data_path), "--output-path", str(output_path)],
    )

    assert result.exit_code == 0
    assert result.stdout == "Melhor experimento: logistic_regression\n"
    tuning = tune_mock.call_args.args[1]
    assert tuning.output == output_path


def test_predict_writes_the_probabilities_of_the_champion(
    mocker: MockerFixture, make_listings: ListingFactory, tmp_path: Path
) -> None:
    model = mocker.Mock(version="3")
    model.predict_proba.return_value = np.array([0.7, 0.1])
    load_mock = mocker.patch(
        "pet_adoption.cli.load_inference_model", return_value=model
    )
    input_path, output_path = tmp_path / "listings.csv", tmp_path / "predictions.csv"
    make_listings({"nome": "Rex"}, {"nome": None}).to_csv(input_path, index=False)

    result = CliRunner().invoke(app, ["predict", str(input_path), str(output_path)])

    assert result.exit_code == 0
    load_mock.assert_called_once_with("http://127.0.0.1:5000", "pet-adoption")
    predictions = pd.read_csv(output_path)
    assert predictions["id_pet"].tolist() == ["P00001", "P00002"]
    assert predictions["proba"].tolist() == [0.7, 0.1]


@pytest.mark.slow
def test_predict_uses_the_promoted_model_of_the_registry(
    data_path: Path, make_listings: ListingFactory, mlflow_uri: str, tmp_path: Path
) -> None:
    options = ["--data-path", str(data_path)]
    model_path = tmp_path / "model.skops"
    model_options = ["--model-path", str(model_path)]
    CliRunner().invoke(app, ["train", *options, *model_options])
    CliRunner().invoke(
        app,
        ["evaluate", *options, *model_options, "--raw-data-path", str(data_path)],
    )
    CliRunner().invoke(app, ["promote", *options])
    input_path, output_path = tmp_path / "listings.csv", tmp_path / "predictions.csv"
    listings = make_listings({"porte": "GRANDE"}, {"idade_meses": 999.0})
    listings.to_csv(input_path, index=False)

    result = CliRunner().invoke(app, ["predict", str(input_path), str(output_path)])

    assert result.exit_code == 0
    expected = load_model(model_path).predict_proba(load_listings(input_path))[:, 1]
    assert pd.read_csv(output_path)["proba"].tolist() == expected.tolist()


def test_serve_starts_the_api_with_the_options(mocker: MockerFixture) -> None:
    run_mock = mocker.patch("pet_adoption.serving.api.uvicorn.run")

    result = CliRunner().invoke(app, ["serve", "--port", "8001", "--reload"])

    assert result.exit_code == 0
    # a fábrica cria a aplicação, e os registros do servidor são os do projeto
    run_mock.assert_called_once_with(
        "pet_adoption.serving.api:create_app",
        factory=True,
        host="127.0.0.1",
        port=8001,
        reload=True,
        reload_dirs=[str(Path(pet_adoption.__file__).parent)],
        log_config=None,
        access_log=False,
    )


def test_version_option_shows_the_installed_version() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout == f"pet-adoption {__version__}\n"


def test_ingest_appends_the_new_listings_of_the_incoming_zone(
    make_listings: ListingFactory,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    raw_path = tmp_path / "raw.csv"
    make_listings({}, {}).to_csv(raw_path, index=False)
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    make_listings({"id_pet": "P00002"}, {"id_pet": "P00003"}).to_csv(
        incoming / "batch_3.csv", index=False
    )
    monkeypatch.setenv("PET_ADOPTION_PATHS__DATA", str(raw_path))
    monkeypatch.setenv("PET_ADOPTION_PATHS__INCOMING", str(incoming))
    monkeypatch.setenv("PET_ADOPTION_PATHS__QUARANTINE", str(tmp_path / "none.csv"))

    result = CliRunner().invoke(app, ["ingest"])

    assert result.exit_code == 0, result.output
    assert (
        "Anúncios novos na extração: 1. Corrigidos da quarentena: 0. "
        "Lotes lidos: 1. Repetidos descartados: 1." in result.output
    )
    assert len(pd.read_csv(raw_path)) == 3
