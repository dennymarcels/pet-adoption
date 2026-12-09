"""Testes do gerador de lotes, que simula a chegada de anúncios novos."""

import hashlib
from pathlib import Path

import pandas as pd
import pytest
import yaml
from generate_batch import Mode, app, generate, select_columns
from typer.testing import CliRunner

from pet_adoption.data.validate import validate_raw

# o ponteiro do DVC da base do projeto, com o hash do arquivo
BASE_POINTER = Path(__file__).parents[2] / "data" / "raw" / "pets_adoption_br.csv.dvc"


def test_the_same_seed_generates_the_same_batch() -> None:
    pd.testing.assert_frame_equal(generate(200, seed=7), generate(200, seed=7))


def test_another_seed_generates_another_batch() -> None:
    assert not generate(200, seed=7).equals(generate(200, seed=8))


def test_the_base_seed_generates_the_project_base(tmp_path: Path) -> None:
    path = tmp_path / "base.csv"
    generate(3000, seed=2026).to_csv(path, index=False)

    expected = yaml.safe_load(BASE_POINTER.read_text())["outs"][0]["md5"]
    assert hashlib.md5(path.read_bytes()).hexdigest() == expected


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
