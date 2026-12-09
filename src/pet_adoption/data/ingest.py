"""Ingestão dos lotes novos: os anúncios que chegam são anexados à extração.

Um anúncio que já está na extração e na quarentena é a correção de um anúncio
recusado: ele substitui a linha antiga.
"""

__all__ = ["Ingestion", "find_batches", "ingest"]

import csv
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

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
        corrected: os anúncios da quarentena trocados pela versão do lote.
        repeated: os anúncios descartados, porque o `id_pet` já estava na
            extração, fora da quarentena, ou se repetia nos lotes.
    """

    batches: int
    new: int
    corrected: int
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


def ingest(source: str, data_path: Path, quarantine_path: Path) -> Ingestion:
    """Anexa à extração os anúncios dos lotes que ainda não estão nela.

    O `id_pet` decide se o anúncio é novo: um lote que chega 2 vezes não muda
    a extração. As linhas da extração não são regravadas, só as novas entram
    no fim do arquivo; a validação fica com o comando `prepare`. A exceção é
    a correção: um anúncio que já está na extração e na quarentena, a da
    última validação, substitui a linha antiga, e só ela muda.

    Args:
        source: o arquivo de um lote ou a pasta dos lotes, local ou na nuvem.
        data_path: a extração, o CSV dos anúncios brutos.
        quarantine_path: a quarentena da última validação; sem o arquivo,
            nenhum anúncio é tratado como correção.

    Returns:
        Quantos lotes foram lidos e quantos anúncios entraram, foram
        corrigidos e foram descartados.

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
    quarantined = (
        set(pd.read_csv(quarantine_path, usecols=["id_pet"])["id_pet"])
        if quarantine_path.exists()
        else set()
    )
    unique = arrived.drop_duplicates("id_pet")
    corrections = unique[unique["id_pet"].isin(known & quarantined)]
    new = unique[~unique["id_pet"].isin(known)]
    if len(corrections):
        _replace_rows(data_path, corrections)
    new.to_csv(data_path, mode="a", header=False, index=False)

    result = Ingestion(
        batches=len(batch_paths),
        new=len(new),
        corrected=len(corrections),
        repeated=len(arrived) - len(new) - len(corrections),
    )
    _logger.info(
        "batches_ingested",
        source=source,
        data_path=str(data_path),
        batches=result.batches,
        new=result.new,
        corrected=result.corrected,
        repeated=result.repeated,
    )
    return result


def _records(file: TextIO) -> Iterator[tuple[list[str], str]]:
    """Lê um CSV registro a registro, com o texto original de cada um.

    O texto original deixa regravar as linhas sem mudar nenhum byte; um campo
    entre aspas pode ter quebras de linha, e o registro, mais de uma linha.
    """
    consumed: list[str] = []

    def lines() -> Iterator[str]:
        for line in file:
            consumed.append(line)
            yield line

    for fields in csv.reader(lines()):
        yield fields, "".join(consumed)
        consumed.clear()


def _replace_rows(data_path: Path, corrections: pd.DataFrame) -> None:
    """Troca as linhas dos anúncios corrigidos, sem mudar as outras.

    Um `id_pet` repetido na extração, recusado por isso, fica numa linha só: a
    primeira recebe a correção, e as outras saem.
    """
    rendered = {
        id_pet: corrections[corrections["id_pet"] == id_pet].to_csv(
            header=False, index=False
        )
        for id_pet in corrections["id_pet"]
    }
    with data_path.open(newline="", encoding="utf-8") as file:
        records = _records(file)
        header, header_text = next(records)
        id_column = header.index("id_pet")
        kept = [header_text]
        for fields, text in records:
            id_pet = fields[id_column]
            if id_pet not in rendered:
                kept.append(text)
            elif rendered[id_pet]:
                kept.append(rendered[id_pet])
                rendered[id_pet] = ""
    data_path.write_text("".join(kept), encoding="utf-8", newline="")
