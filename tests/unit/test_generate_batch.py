"""Testes do gerador de lotes, que simula a chegada de anúncios novos."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import generate_batch
import httpx2
import pandas as pd
import pytest
from generate_batch import (
    BATCH_ARRIVED,
    Mode,
    Publication,
    announce,
    app,
    generate,
    publish,
    select_columns,
)
from prefect.settings import PREFECT_API_URL, temporary_settings
from typer.testing import CliRunner

from pet_adoption.data.validate import validate_raw

# a cópia da base do projeto, de antes de qualquer lote: a extração cresce a cada
# lote ingerido
BASE = Path(__file__).parents[1] / "characterization" / "fixtures" / "listings.csv"


@pytest.fixture(autouse=True)
def without_orchestrator() -> Iterator[None]:
    """Sem o servidor do Prefect, que o arquivo `.env` pode configurar."""
    with temporary_settings(updates={PREFECT_API_URL: None}):
        yield


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    """Os eventos que o gerador envia, com o servidor do Prefect configurado."""
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(
        generate_batch, "emit_event", lambda **event: sent.append(event)
    )
    with temporary_settings(updates={PREFECT_API_URL: "http://prefect:4200/api"}):
        yield sent


def test_the_same_seed_generates_the_same_batch() -> None:
    pd.testing.assert_frame_equal(generate(200, seed=7), generate(200, seed=7))


def test_another_seed_generates_another_batch() -> None:
    assert not generate(200, seed=7).equals(generate(200, seed=8))


def test_the_base_seed_generates_the_project_base(tmp_path: Path) -> None:
    path = tmp_path / "base.csv"
    generate(3000, seed=2026).to_csv(path, index=False)

    assert path.read_bytes() == BASE.read_bytes()


def test_the_ids_start_at_the_first_id() -> None:
    listings = generate(3, seed=7, first_id=23000)

    assert listings["id_pet"].tolist() == ["P23000", "P23001", "P23002"]


def test_the_cat_share_changes_the_population() -> None:
    cats = generate(2000, seed=7, cat_share=0.8)["tipo"].eq("Gato").mean()

    assert cats == pytest.approx(0.8, abs=0.03)


def test_the_target_shift_changes_the_adoption_rate() -> None:
    def adoption(target_shift: float) -> float:
        listings = generate(2000, seed=7, target_shift=target_shift)
        return float(listings["adotado_rapido"].eq("Sim").mean())

    assert adoption(1.0) > adoption(0.0) + 0.1


def test_the_batch_follows_the_data_contract(tmp_path: Path) -> None:
    listings = generate(3000, seed=7, first_id=23000)

    valid = validate_raw(listings, tmp_path / "quarantine.csv")

    assert len(valid) == len(listings)


def test_the_refused_share_sends_listings_to_the_quarantine(tmp_path: Path) -> None:
    listings = generate(3000, seed=7, refused_share=0.02)

    valid = validate_raw(listings, tmp_path / "quarantine.csv")

    assert len(listings) - len(valid) == pytest.approx(60, abs=20)


@pytest.mark.parametrize(
    ("mode", "removed"),
    [
        (Mode.FULL, set()),
        (Mode.BATCH, {"adotado_rapido", "dias_desde_listagem"}),
        (Mode.LABELS, set(generate(1, seed=7).columns) - {"id_pet", "adotado_rapido"}),
    ],
)
def test_the_mode_selects_what_is_known_at_the_time(
    mode: Mode, removed: set[str]
) -> None:
    listings = generate(10, seed=7)

    selected = select_columns(listings, mode)

    assert set(listings.columns) - set(selected.columns) == removed


def test_the_command_writes_the_batch_in_the_incoming_zone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PET_ADOPTION_PATHS__INCOMING", str(tmp_path / "incoming"))

    result = CliRunner().invoke(
        app, ["--seed", "7", "--n", "20", "--first-id", "23000", "--mode", "batch"]
    )

    assert result.exit_code == 0, result.output
    batch = pd.read_csv(tmp_path / "incoming" / "batch_23000.csv")
    assert len(batch) == 20
    assert "adotado_rapido" not in batch.columns


def test_the_command_writes_the_batch_in_the_output(tmp_path: Path) -> None:
    output = tmp_path / "lote.csv"

    result = CliRunner().invoke(
        app, ["--seed", "7", "--n", "5", "--output", str(output)]
    )

    assert result.exit_code == 0, result.output
    assert len(pd.read_csv(output)) == 5


def test_the_full_batch_announces_its_arrival(
    events: list[dict[str, Any]], tmp_path: Path
) -> None:
    output = str(tmp_path / "batch_23000.csv")

    result = CliRunner().invoke(app, ["--seed", "7", "--n", "5", "--output", output])

    assert result.exit_code == 0, result.output
    assert f"Evento {BATCH_ARRIVED} enviado ao Prefect." in result.output
    assert events == [
        {
            "event": BATCH_ARRIVED,
            "resource": {"prefect.resource.id": "pet-adoption.batch.batch_23000"},
            "payload": {"source": output},
        }
    ]


def test_a_batch_without_the_target_is_not_announced(
    events: list[dict[str, Any]], tmp_path: Path
) -> None:
    output = str(tmp_path / "batch_23000.csv")

    CliRunner().invoke(
        app, ["--seed", "7", "--n", "5", "--mode", "batch", "--output", output]
    )

    assert events == []


def test_without_the_orchestrator_nothing_is_announced() -> None:
    assert not announce("data/incoming/batch_23000.csv")


@pytest.fixture
def api_requests(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Os lotes que o gerador envia à API, respondidos por uma API falsa."""
    sent: list[dict[str, Any]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/predict/batch"
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json={})

    client = httpx2.Client
    monkeypatch.setattr(
        httpx2,
        "Client",
        lambda **options: client(transport=httpx2.MockTransport(answer), **options),
    )
    return sent


def test_the_batch_is_published_in_chunks_with_the_identifiers(
    api_requests: list[dict[str, Any]],
) -> None:
    listings = select_columns(
        generate(250, seed=7, first_id=23000, dirt_multiplier=0), Mode.BATCH
    )

    with httpx2.Client(base_url="http://api") as client:
        result = publish(listings, client)

    assert result == Publication(published=250, refused=0, requests=3)
    assert [len(batch["listings"]) for batch in api_requests] == [100, 100, 50]
    assert api_requests[0]["id_pets"][:2] == ["P23000", "P23001"]
    assert "id_pet" not in api_requests[0]["listings"][0]


def test_listings_the_contract_refuses_are_not_published(
    api_requests: list[dict[str, Any]],
) -> None:
    listings = select_columns(generate(10, seed=7, dirt_multiplier=0), Mode.BATCH)
    listings.loc[[2, 5], "idade_meses"] = 999.0

    with httpx2.Client(base_url="http://api") as client:
        result = publish(listings, client)

    assert result == Publication(published=8, refused=2, requests=1)
    assert "P20002" not in api_requests[0]["id_pets"]


def test_the_command_publishes_the_batch_without_writing_it(
    api_requests: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("PET_ADOPTION_PATHS__INCOMING", str(tmp_path / "incoming"))

    result = CliRunner().invoke(
        app,
        ["--seed", "7", "--n", "20", "--mode", "batch", "--api-url", "http://api"],
    )

    assert result.exit_code == 0, result.output
    assert "Anúncios publicados em http://api: 20, em 1 requisições." in result.output
    assert not (tmp_path / "incoming").exists()


def test_only_the_publication_batch_goes_to_the_api() -> None:
    result = CliRunner().invoke(
        app, ["--seed", "7", "--n", "5", "--api-url", "http://api"]
    )

    assert result.exit_code == 2
    # o trecho sem os nomes das opções, que o Rich colore no GitHub Actions
    assert "só o lote da publicação" in result.output
