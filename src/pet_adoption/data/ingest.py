"""Ingestão dos lotes novos: os anúncios que chegam são anexados à extração."""

__all__ = ["Ingestion", "find_batches", "ingest"]

from dataclasses import dataclass
from pathlib import Path

import fsspec
import pandas as pd
import structlog

_logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Ingestion:
    """O resultado de uma ingestão.

    Attributes:
        batches: os lotes lidos.
        new: os anúncios anexados à extração.
        repeated: os anúncios descartados, porque o `id_pet` já estava na
            extração ou se repetia nos lotes.
    """

    batches: int
    new: int
    repeated: int


def find_batches(source: str) -> list[str]:
    """Lista os lotes de uma origem: um arquivo CSV ou uma pasta de arquivos CSV.

    A origem é local ou na nuvem, como `gs://<bucket>/incoming`: a mesma
    função lê as 2.

    Args:
        source: o arquivo de um lote ou a pasta dos lotes.

    Returns:
        Os endereços dos lotes, em ordem alfabética, no formato da origem; uma
        lista vazia se a pasta não existir ou não tiver lotes.
    """
    filesystem, path = fsspec.url_to_fs(source)
    if not filesystem.isdir(path):
        return [source] if filesystem.exists(path) else []
    found = filesystem.glob(f"{path.rstrip('/')}/*.csv")
    if "://" in source:
        # o glob devolve o endereço sem o protocolo: ele volta, como na origem
        found = [filesystem.unstrip_protocol(batch) for batch in found]
    return sorted(found)


def ingest(source: str, data_path: Path) -> Ingestion:
    """Anexa à extração os anúncios dos lotes que ainda não estão nela.

    O `id_pet` decide se o anúncio é novo: um lote que chega 2 vezes não muda
    a extração. As linhas da extração não são regravadas, só as novas entram
    no fim do arquivo; a validação fica com o comando `prepare`.

    Args:
        source: o arquivo de um lote ou a pasta dos lotes, local ou na nuvem.
        data_path: a extração, o CSV dos anúncios brutos.

    Returns:
        Quantos lotes foram lidos e quantos anúncios entraram e foram descartados.

    Raises:
        ValueError: se um lote não tiver as mesmas colunas da extração.
    """
    batch_paths = find_batches(source)
    columns = pd.read_csv(data_path, nrows=0).columns.tolist()
    batches = []
    for batch_path in batch_paths:
        batch = pd.read_csv(batch_path)
        if sorted(batch.columns) != sorted(columns):
            raise ValueError(
                f"O lote {batch_path} não tem as colunas da extração: "
                f"{', '.join(batch.columns)}"
            )
        batches.append(batch[columns])

    arrived = pd.concat(batches) if batches else pd.DataFrame(columns=columns)
    known = set(pd.read_csv(data_path, usecols=["id_pet"])["id_pet"])
    new = arrived.drop_duplicates("id_pet")
    new = new[~new["id_pet"].isin(known)]
    new.to_csv(data_path, mode="a", header=False, index=False)

    result = Ingestion(
        batches=len(batch_paths), new=len(new), repeated=len(arrived) - len(new)
    )
    _logger.info(
        "batches_ingested",
        source=source,
        data_path=str(data_path),
        batches=result.batches,
        new=result.new,
        repeated=result.repeated,
    )
    return result
