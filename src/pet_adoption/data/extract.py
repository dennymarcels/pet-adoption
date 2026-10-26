"""Leitura dos anúncios a partir da fonte de dados."""

__all__ = ["load_listings"]

from pathlib import Path

import pandas as pd
import structlog

_logger = structlog.get_logger(__name__)


def load_listings(path: Path) -> pd.DataFrame:
    """Lê os anúncios de um arquivo CSV.

    Args:
        path: caminho do arquivo, no formato da base `pets_adoption_br.csv`.

    Returns:
        Os anúncios, com as colunas da base.
    """
    listings = pd.read_csv(path)
    _logger.info("listings_loaded", path=str(path), rows=len(listings))
    return listings
