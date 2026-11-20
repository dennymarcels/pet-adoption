"""Teste de integração: dos anúncios em CSV aos dados prontos para o treino."""

from pathlib import Path

import pytest
from conftest import ListingFactory

from pet_adoption.cli import prepare_data

pytestmark = pytest.mark.integration


def test_prepare_data_reads_validates_and_treats(
    make_listings: ListingFactory, tmp_path: Path
) -> None:
    data_path = tmp_path / "listings.csv"
    make_listings(*[{}] * 29, {"idade_meses": 999.0, "porte": "GRANDE"}).to_csv(
        data_path, index=False
    )

    data = prepare_data(data_path, tmp_path / "quarantine.csv")

    assert len(data) == 30
    assert data["idade_meses"].isna().sum() == 1
    assert set(data["porte"]) == {"Medio", "Grande"}
    assert {"alvo", "tem_nome", "tamanho_descricao"} <= set(data.columns)


def test_prepare_data_rejects_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="missing.csv"):
        prepare_data(tmp_path / "missing.csv", tmp_path / "quarantine.csv")
