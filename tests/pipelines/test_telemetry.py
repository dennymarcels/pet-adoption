"""Testes das métricas dos fluxos, pelo leitor em memória."""

import time
from pathlib import Path

import pytest
from conftest import ListingFactory, points
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from pet_adoption.config import get_settings
from pipelines.telemetry import measure_flow, quarantine_share


def test_a_successful_run_is_measured(
    flow_metrics: InMemoryMetricReader,
) -> None:
    before = time.time()

    with measure_flow("monitor-pipeline"):
        pass

    (run,) = points(flow_metrics, "pet_adoption.flow.runs")
    assert run.attributes == {"flow": "monitor-pipeline", "result": "success"}
    assert run.value == 1
    (duration,) = points(flow_metrics, "pet_adoption.flow.duration")
    assert duration.count == 1
    (memory,) = points(flow_metrics, "pet_adoption.flow.memory.peak")
    assert memory.value > 10 * 2**20
    (success,) = points(flow_metrics, "pet_adoption.flow.last_success")
    assert before <= success.value <= time.time()
    assert points(flow_metrics, "pet_adoption.train.promoted") == []


def test_a_failed_run_is_measured_without_a_success(
    flow_metrics: InMemoryMetricReader,
) -> None:
    with pytest.raises(RuntimeError), measure_flow("train-pipeline"):
        raise RuntimeError("falhou")

    (run,) = points(flow_metrics, "pet_adoption.flow.runs")
    assert run.attributes == {"flow": "train-pipeline", "result": "failure"}
    assert points(flow_metrics, "pet_adoption.flow.last_success") == []


def test_the_training_sends_the_quarantine_and_the_promotion(
    flow_metrics: InMemoryMetricReader,
) -> None:
    with measure_flow("train-pipeline") as run:
        run.record_training(quarantine_share=0.03, promoted=False)

    (quarantine,) = points(flow_metrics, "pet_adoption.train.quarantine_share")
    assert quarantine.value == 0.03
    (promoted,) = points(flow_metrics, "pet_adoption.train.promoted")
    assert promoted.value == 0


def test_without_the_receiver_nothing_is_measured() -> None:
    with measure_flow("monitor-pipeline") as run:
        run.record_training(quarantine_share=0.5, promoted=True)


def test_the_quarantine_share_counts_the_refused_listings(
    make_listings: ListingFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    make_listings({}).to_csv(tmp_path / "quarantine.csv", index=False)
    make_listings(*[{}] * 3).to_csv(tmp_path / "prepared.csv", index=False)
    monkeypatch.setenv(
        "PET_ADOPTION_PATHS__QUARANTINE", str(tmp_path / "quarantine.csv")
    )
    monkeypatch.setenv("PET_ADOPTION_PATHS__PREPARED", str(tmp_path / "prepared.csv"))

    assert quarantine_share(get_settings().paths) == 0.25
