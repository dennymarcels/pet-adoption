"""Testes da ingestão dos lotes novos na extração."""

from pathlib import Path

import fsspec
import pandas as pd
import pytest
from conftest import ListingFactory

from pet_adoption.data.ingest import Ingestion, find_batches, ingest


@pytest.fixture
def data_path(make_listings: ListingFactory, tmp_path: Path) -> Path:
    """A extração, com 3 anúncios, P00001 a P00003."""
    path = tmp_path / "raw.csv"
    make_listings({}, {}, {}).to_csv(path, index=False)
    return path


@pytest.fixture
def incoming(tmp_path: Path) -> Path:
    """A zona de chegada, vazia."""
    path = tmp_path / "incoming"
    path.mkdir()
    return path


def test_the_new_listings_are_appended(
    make_listings: ListingFactory, data_path: Path, incoming: Path
) -> None:
    before = data_path.read_bytes()
    make_listings({"id_pet": "P00004"}, {"id_pet": "P00005"}).to_csv(
        incoming / "batch.csv", index=False
    )

    result = ingest(str(incoming), data_path)

    assert result == Ingestion(batches=1, new=2, repeated=0)
    assert data_path.read_bytes().startswith(before)
    assert pd.read_csv(data_path)["id_pet"].tolist()[-2:] == ["P00004", "P00005"]


def test_the_known_and_repeated_listings_are_discarded(
    make_listings: ListingFactory, data_path: Path, incoming: Path
) -> None:
    make_listings({"id_pet": "P00003"}, {"id_pet": "P00004"}).to_csv(
        incoming / "batch_1.csv", index=False
    )
    make_listings({"id_pet": "P00004"}).to_csv(incoming / "batch_2.csv", index=False)

    result = ingest(str(incoming), data_path)

    assert result == Ingestion(batches=2, new=1, repeated=2)
    assert pd.read_csv(data_path)["id_pet"].tolist() == [
        "P00001",
        "P00002",
        "P00003",
        "P00004",
    ]


def test_a_batch_that_arrives_twice_does_not_change_the_data(
    make_listings: ListingFactory, data_path: Path, incoming: Path
) -> None:
    make_listings({"id_pet": "P00004"}).to_csv(incoming / "batch.csv", index=False)
    ingest(str(incoming), data_path)
    after_first = data_path.read_bytes()

    result = ingest(str(incoming / "batch.csv"), data_path)

    assert result == Ingestion(batches=1, new=0, repeated=1)
    assert data_path.read_bytes() == after_first


def test_the_columns_follow_the_data_order(
    make_listings: ListingFactory, data_path: Path, incoming: Path
) -> None:
    batch = make_listings({"id_pet": "P00004"})
    batch[batch.columns[::-1]].to_csv(incoming / "batch.csv", index=False)

    ingest(str(incoming), data_path)

    pd.testing.assert_frame_equal(
        pd.read_csv(data_path).tail(1).reset_index(drop=True),
        batch.astype(pd.read_csv(data_path).dtypes.to_dict()),
    )


def test_a_batch_without_the_data_columns_is_refused(
    make_listings: ListingFactory, data_path: Path, incoming: Path
) -> None:
    before = data_path.read_bytes()
    make_listings({"id_pet": "P00004"}).drop(columns="adotado_rapido").to_csv(
        incoming / "batch.csv", index=False
    )

    with pytest.raises(ValueError, match="não tem as colunas da extração"):
        ingest(str(incoming), data_path)

    assert data_path.read_bytes() == before


def test_without_batches_nothing_changes(data_path: Path, tmp_path: Path) -> None:
    before = data_path.read_bytes()

    result = ingest(str(tmp_path / "missing"), data_path)

    assert result == Ingestion(batches=0, new=0, repeated=0)
    assert data_path.read_bytes() == before


def test_the_batches_are_found_in_order(incoming: Path) -> None:
    for name in ["batch_2.csv", "batch_1.csv", "notes.txt"]:
        (incoming / name).write_text("id_pet\n")

    assert find_batches(str(incoming)) == [
        str(incoming / "batch_1.csv"),
        str(incoming / "batch_2.csv"),
    ]


def test_the_batches_in_the_cloud_keep_the_address(
    make_listings: ListingFactory, data_path: Path
) -> None:
    # o sistema de arquivos em memória do fsspec faz o papel do bucket
    filesystem = fsspec.filesystem("memory")
    with filesystem.open("/incoming/batch_4.csv", "w") as batch:
        make_listings({"id_pet": "P00004"}).to_csv(batch, index=False)

    assert find_batches("memory://incoming") == ["memory:///incoming/batch_4.csv"]
    assert ingest("memory://incoming", data_path).new == 1
    filesystem.rm("/incoming", recursive=True)
