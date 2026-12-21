"""Testes do fluxo de treino, com um servidor do Prefect temporário."""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import ListingFactory
from prefect import flow
from prefect.exceptions import ParameterTypeError
from prefect.testing.utilities import prefect_test_harness

from pipelines import flows
from pipelines.flows import DATA_COMMIT, CommandError, run_command, train_pipeline

Command = tuple[str, ...]


@pytest.fixture(autouse=True, scope="module")
def prefect_server() -> Iterator[None]:
    """Um servidor do Prefect temporário, com um banco próprio, para o módulo.

    O servidor tem até 2 minutos para subir, e não os 30 s do padrão: numa máquina
    ocupada, como a do CI rodando a suíte inteira, 30 s não bastam.
    """
    with prefect_test_harness(server_startup_timeout=120):
        yield


@pytest.fixture(autouse=True)
def quarantine(
    make_listings: ListingFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A quarentena da execução, com 2 anúncios recusados."""
    path = tmp_path / "quarantine.csv"
    make_listings({}, {}).to_csv(path, index=False)
    monkeypatch.setenv("PET_ADOPTION_PATHS__QUARANTINE", str(path))


@pytest.fixture
def commands(monkeypatch: pytest.MonkeyPatch) -> list[Command]:
    """Os comandos que o fluxo roda, sem rodá-los: cada um devolve uma saída."""
    calls: list[Command] = []

    def fake_run(*command: str) -> str:
        calls.append(command)
        return f"Saída de {command[1]}."

    monkeypatch.setattr(flows, "run_command", fake_run)
    return calls


def fail_on(
    monkeypatch: pytest.MonkeyPatch, failing: Command, times: int = 1
) -> list[Command]:
    """Os comandos que o fluxo roda, com um que falha nas primeiras vezes."""
    calls: list[Command] = []

    def fake_run(*command: str) -> str:
        calls.append(command)
        if command == failing and calls.count(command) <= times:
            raise CommandError("falhou")
        return "ok"

    monkeypatch.setattr(flows, "run_command", fake_run)
    return calls


def test_the_pipeline_runs_the_project_commands_in_order(
    commands: list[Command],
) -> None:
    train_pipeline()

    assert commands == [
        ("pet-adoption", "ingest"),
        ("dvc", "repro", "train"),
        ("dvc", "repro", "evaluate"),
        ("pytest", "-m", "model", "tests/model", "--no-cov"),
        ("pet-adoption", "promote"),
    ]


def test_the_batch_is_passed_to_the_ingestion(commands: list[Command]) -> None:
    train_pipeline("data/incoming/batch_23000.csv")

    assert commands[0] == (
        "pet-adoption",
        "ingest",
        "--source",
        "data/incoming/batch_23000.csv",
    )


def test_the_summary_shows_the_ingestion_the_quarantine_and_the_promotion(
    commands: list[Command],
) -> None:
    summary = train_pipeline()

    assert "Saída de ingest." in summary
    assert "2 anúncios recusados pelo contrato" in summary
    assert "Saída de promote." in summary


def test_a_model_that_fails_the_tests_is_not_promoted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fail_on(monkeypatch, ("pytest", "-m", "model", "tests/model", "--no-cov"))

    with pytest.raises(CommandError):
        train_pipeline()

    assert ("pet-adoption", "promote") not in calls


def test_the_evaluation_is_retried_without_training_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        flows, "evaluate", flows.evaluate.with_options(retry_delay_seconds=0)
    )
    calls = fail_on(monkeypatch, ("dvc", "repro", "evaluate"))

    train_pipeline()

    assert calls.count(("dvc", "repro", "evaluate")) == 2
    assert calls.count(("dvc", "repro", "train")) == 1


def test_an_invalid_parameter_is_refused_before_any_command(
    commands: list[Command],
) -> None:
    with pytest.raises(ParameterTypeError):
        train_pipeline(source=["data/incoming"])  # type: ignore[call-overload]

    assert commands == []


def test_publishing_brings_the_data_and_opens_the_pull_request(
    commands: list[Command],
) -> None:
    summary = train_pipeline(publish=True)

    branch = commands[8][3]
    assert branch.startswith("data/")
    assert commands[:3] == [
        ("dvc", "pull"),
        ("pet-adoption", "ingest"),
        ("dvc", "repro", "--pull", "train"),
    ]
    assert commands[6:] == [
        ("dvc", "push", "--run-cache"),
        ("git", "status", "--porcelain", "--untracked-files=no"),
        ("git", "switch", "--create", branch),
        ("git", "commit", "--all", "--message", DATA_COMMIT),
        ("git", "push", "--set-upstream", "origin", branch),
        ("gh", "pr", "create", "--base", "main", "--head", branch,
         "--title", DATA_COMMIT, "--body", summary),
    ]  # fmt: skip


def test_without_new_data_there_is_no_pull_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Command] = []

    def fake_run(*command: str) -> str:
        calls.append(command)
        # o git status sem nada: os ponteiros do DVC não mudaram
        return "" if command[:2] == ("git", "status") else "ok"

    monkeypatch.setattr(flows, "run_command", fake_run)

    train_pipeline(publish=True)

    assert calls[-1] == ("git", "status", "--porcelain", "--untracked-files=no")


@flow
def run(command: list[str]) -> str:
    """Roda um comando dentro de um fluxo, onde há o registrador da execução."""
    return run_command(*command)


def test_the_command_output_is_returned() -> None:
    assert run([sys.executable, "-c", "print('pronto')"]) == "pronto"


def test_a_failing_command_raises_an_error() -> None:
    with pytest.raises(CommandError, match="terminou com o código 3"):
        run([sys.executable, "-c", "raise SystemExit(3)"])
