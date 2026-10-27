"""Validação dos anúncios: quarentena das linhas inválidas e falha rápida."""

__all__ = ["validate_raw", "validate_clean"]

from pathlib import Path

import pandas as pd
import pandera.pandas as pa
import structlog

from pet_adoption.data.domain import MAX_QUARANTINE_FRACTION
from pet_adoption.data.schemas import CleanListingSchema, RawListingSchema

_logger = structlog.get_logger(__name__)


def validate_raw(listings: pd.DataFrame, quarantine_path: Path) -> pd.DataFrame:
    """Valida os anúncios brutos e separa as linhas inválidas em quarentena.

    Um problema estrutural, como uma coluna que falta, interrompe o pipeline.
    Os problemas pontuais tiram a linha do pipeline: ela vai para o arquivo de
    quarentena, com o motivo na coluna `motivo`. Uma quarentena acima de
    `MAX_QUARANTINE_FRACTION` também interrompe o pipeline.

    Args:
        listings: anúncios lidos da fonte.
        quarantine_path: arquivo CSV da quarentena, regravado a cada execução.

    Returns:
        Só os anúncios válidos.

    Raises:
        pa.errors.SchemaErrors: se houver um problema estrutural.
        ValueError: se a quarentena passar do limite.
    """
    try:
        RawListingSchema.validate(listings, lazy=True)
        failures = pd.DataFrame(columns=["index", "check"])
    except pa.errors.SchemaErrors as errors:
        failures = errors.failure_cases
        if failures["index"].isna().any():
            raise
    reasons = failures.groupby("index")["check"].agg(
        lambda checks: "; ".join(sorted(set(checks.astype(str))))
    )
    quarantine = listings.loc[reasons.index].assign(motivo=reasons)
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    quarantine.to_csv(quarantine_path, index=False)
    log = _logger.warning if len(quarantine) else _logger.info
    log(
        "listings_validated",
        valid=len(listings) - len(quarantine),
        quarantined=len(quarantine),
        quarantine_path=str(quarantine_path),
    )
    if len(quarantine) > MAX_QUARANTINE_FRACTION * len(listings):
        raise ValueError(
            f"{len(quarantine)} de {len(listings)} anúncios em quarentena: "
            f"acima do limite de {MAX_QUARANTINE_FRACTION:.0%}"
        )
    return listings.drop(index=reasons.index)


def validate_clean(listings: pd.DataFrame) -> pd.DataFrame:
    """Confere o resultado da limpeza, com falha rápida.

    Um valor fora das regras aqui é um defeito do nosso código, e não da
    fonte: por isso, interrompe o pipeline.

    Args:
        listings: anúncios depois do alvo e da limpeza.

    Returns:
        Os mesmos anúncios, validados.
    """
    return CleanListingSchema.validate(listings)
