"""Testes dos fluxos de treino e de monitoramento, com um Prefect temporário."""

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import ListingFactory, points
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from prefect import flow
from prefect.exceptions import ParameterTypeError
from prefect.testing.utilities import prefect_test_harness

from pet_adoption.monitoring import RETRAIN_REQUESTED
from pipelines import flows
from pipelines.flows import (
    DATA_COMMIT,
    RETRAIN_EVENT,
    CommandError,
    monitor_pipeline,
    run_command,
    train_pipeline,
)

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
    """A quarentena da execução, com 2 anúncios recusados, e os 8 preparados."""
    path = tmp_path / "quarantine.csv"
    make_listings({}, {}).to_csv(path, index=False)
    monkeypatch.setenv("PET_ADOPTION_PATHS__QUARANTINE", str(path))
    prepared = tmp_path / "prepared.csv"
    make_listings(*[{}] * 8).to_csv(prepared, index=False)
    monkeypatch.setenv("PET_ADOPTION_PATHS__PREPARED", str(prepared))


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
        ("gh", "pr", "merge", "Saída de pr.", "--auto", "--squash"),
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


def test_the_training_measures_the_quarantine_and_the_promotion(
    monkeypatch: pytest.MonkeyPatch, flow_metrics: InMemoryMetricReader
) -> None:
    def fake_run(*command: str) -> str:
        if command[1] == "promote":
            return "Versão 2 promovida a @champion: não havia campeão."
        return "ok"

    monkeypatch.setattr(flows, "run_command", fake_run)

    train_pipeline()

    (quarantine,) = points(flow_metrics, "pet_adoption.train.quarantine_share")
    assert quarantine.value == 0.2
    (promoted,) = points(flow_metrics, "pet_adoption.train.promoted")
    assert promoted.value == 1
    (run,) = points(flow_metrics, "pet_adoption.flow.runs")
    assert run.attributes == {"flow": "train-pipeline", "result": "success"}


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Os eventos que o fluxo emite, sem enviá-los ao servidor."""
    emitted: list[dict[str, Any]] = []
    monkeypatch.setattr(flows, "emit_event", lambda **event: emitted.append(event))
    return emitted


def fake_monitor(monkeypatch: pytest.MonkeyPatch, *lines: str) -> list[Command]:
    """Os comandos que o fluxo roda, com o monitoramento dizendo as linhas."""
    calls: list[Command] = []

    def fake_run(*command: str) -> str:
        calls.append(command)
        return "\n".join(lines)

    monkeypatch.setattr(flows, "run_command", fake_run)
    return calls


def test_the_monitoring_with_the_batch_compares_the_labels(
    monkeypatch: pytest.MonkeyPatch, events: list[dict[str, Any]]
) -> None:
    calls = fake_monitor(
        monkeypatch, "geral: 983 predições.", "Nenhum retreino: a evidência ..."
    )

    retrain = monitor_pipeline("gs://bucket/incoming/batch_60000.csv")

    assert calls == [
        ("pet-adoption", "monitor", "--labels", "gs://bucket/incoming/batch_60000.csv")
    ]
    assert not retrain
    assert events == []


def test_the_evidence_for_retraining_emits_the_event(
    monkeypatch: pytest.MonkeyPatch, events: list[dict[str, Any]]
) -> None:
    reasons = f"{RETRAIN_REQUESTED}: geral: 5 colunas com drift (42%), a partir de 30%"
    calls = fake_monitor(monkeypatch, "geral: 1966 predições.", reasons)

    retrain = monitor_pipeline()

    assert calls == [("pet-adoption", "monitor")]
    assert retrain
    (event,) = events
    assert event["event"] == RETRAIN_EVENT
    assert event["resource"]["prefect.resource.id"].startswith(
        "pet-adoption.monitoring."
    )
    assert event["payload"] == {"reasons": reasons}


def test_a_failing_monitoring_does_not_ask_for_retraining(
    monkeypatch: pytest.MonkeyPatch, events: list[dict[str, Any]]
) -> None:
    monkeypatch.setattr(flows, "monitor", flows.monitor.with_options(retries=0))
    fail_on(monkeypatch, ("pet-adoption", "monitor"))

    with pytest.raises(CommandError):
        monitor_pipeline()

    assert events == []


@flow
def run(command: list[str]) -> str:
    """Roda um comando dentro de um fluxo, onde há o registrador da execução."""
    return run_command(*command)


def test_the_command_output_is_returned() -> None:
    assert run([sys.executable, "-c", "print('pronto')"]) == "pronto"


def test_a_failing_command_raises_an_error() -> None:
    with pytest.raises(CommandError, match="terminou com o código 3"):
        run([sys.executable, "-c", "raise SystemExit(3)"])
