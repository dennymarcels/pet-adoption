"""Leitura dos anúncios a partir da fonte de dados."""

__all__ = ["load_listings"]

from pathlib import Path

import pandas as pd
import structlog

_logger = structlog.get_logger(__name__)


def load_listings(path: Path) -> pd.DataFrame:
    """Lê os anúncios de um arquivo CSV, brutos ou preparados.

    Args:
        path: caminho do arquivo: a base, no formato de `pets_adoption_br.csv`,
            ou os anúncios preparados pelo comando `prepare`.

    Returns:
        Os anúncios, com as colunas do arquivo.
    """
    listings = pd.read_csv(path)
    _logger.info("listings_loaded", path=str(path), rows=len(listings))
    return listings
