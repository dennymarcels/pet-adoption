"""Testes da validação dos anúncios e da quarentena."""

from pathlib import Path
from typing import Any

import pandas as pd
import pandera.pandas as pa
import pytest
from conftest import ListingFactory
from structlog.testing import capture_logs

from pet_adoption.data.validate import validate_clean, validate_raw


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        pytest.param({"tipo": "Coelho"}, "isin", id="especie"),
        pytest.param({"sexo": "Indefinido"}, "isin", id="sexo"),
        pytest.param({"vacinado": "Talvez"}, "isin", id="vacinado"),
        pytest.param({"vermifugado": "Talvez"}, "isin", id="vermifugado"),
        pytest.param({"castrado": "Talvez"}, "isin", id="castrado"),
        pytest.param({"porte": "Gigante"}, "known_size", id="porte"),
        pytest.param({"taxa_adocao": -1.0}, "greater_than_or_equal_to(0)", id="taxa"),
        pytest.param({"quantidade": 0}, "greater_than_or_equal_to(1)", id="quantidade"),
        pytest.param(
            {"quantidade": 3, "idade_meses": 24.0}, "litter_of_puppies", id="ninhada"
        ),
    ],
)
def test_invalid_listing_goes_to_quarantine_with_the_reason(
    make_listings: ListingFactory, tmp_path: Path, change: dict[str, Any], reason: str
) -> None:
    listings = make_listings(*[{}] * 49, change)
    quarantine_path = tmp_path / "quarantine.csv"

    valid = validate_raw(listings, quarantine_path)

    quarantine = pd.read_csv(quarantine_path)
    assert len(valid) == 49
    assert quarantine["id_pet"].tolist() == ["P00050"]
    assert reason in quarantine["motivo"].iloc[0]


def test_repeated_id_sends_both_listings_to_quarantine(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    listings = make_listings(*[{}] * 49, {"id_pet": "P00001"})
    quarantine_path = tmp_path / "quarantine.csv"

    valid = validate_raw(listings, quarantine_path)

    quarantine = pd.read_csv(quarantine_path)
    assert len(valid) == 48
    assert quarantine["motivo"].tolist() == ["field_uniqueness"] * 2


def test_valid_listings_leave_the_quarantine_empty(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    quarantine_path = tmp_path / "quarantine.csv"
    valid = validate_raw(make_listings(*[{}] * 50), quarantine_path)
    assert len(valid) == 50
    assert pd.read_csv(quarantine_path).empty


def test_missing_column_stops_the_pipeline(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    listings = make_listings().drop(columns="porte")
    with pytest.raises(pa.errors.SchemaErrors):
        validate_raw(listings, tmp_path / "quarantine.csv")


def test_unknown_column_stops_the_pipeline(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    listings = make_listings().assign(cidade="Recife")
    with pytest.raises(pa.errors.SchemaErrors):
        validate_raw(listings, tmp_path / "quarantine.csv")


def test_quarantine_above_limit_stops_the_pipeline(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    listings = make_listings({}, {"tipo": "Coelho"})
    with pytest.raises(ValueError, match="acima do limite"):
        validate_raw(listings, tmp_path / "quarantine.csv")


def test_validation_logs_the_counts(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    listings = make_listings(*[{}] * 49, {"tipo": "Coelho"})
    quarantine_path = tmp_path / "quarantine.csv"

    with capture_logs() as logs:
        validate_raw(listings, quarantine_path)

    assert logs == [
        {
            "event": "listings_validated",
            "log_level": "warning",
            "valid": 49,
            "quarantined": 1,
            "quarantine_path": str(quarantine_path),
        }
    ]


# um anúncio já tratado e válido, com só as colunas que o schema confere
CLEAN_LISTING: dict[str, Any] = {
    "porte": "Medio",
    "idade_meses": 24.0,
    "quantidade": 1.0,
    "taxa_adocao": 50.0,
    "alvo": 1,
}


def test_clean_listing_passes() -> None:
    listings = pd.DataFrame([CLEAN_LISTING])
    pd.testing.assert_frame_equal(validate_clean(listings), listings)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"porte": "MEDIO"}, id="porte"),
        pytest.param({"idade_meses": -1.0}, id="idade"),
        pytest.param({"quantidade": 11.0}, id="quantidade"),
        pytest.param({"taxa_adocao": 1001.0}, id="taxa"),
        pytest.param({"alvo": 2}, id="alvo"),
    ],
)
def test_clean_schema_rejects_what_the_cleaning_should_have_fixed(
    change: dict[str, Any],
) -> None:
    listings = pd.DataFrame([CLEAN_LISTING | change])
    with pytest.raises(pa.errors.SchemaError):
        validate_clean(listings)
