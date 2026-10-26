"""Regras determinísticas de limpeza dos anúncios."""

__all__ = ["MAX_ADOPTION_FEE", "MAX_QUANTITY", "AGE_SENTINEL", "add_target", "clean"]

import pandas as pd
import structlog

_logger = structlog.get_logger(__name__)

MAX_ADOPTION_FEE = 1000.0  # acima disso, erro de digitação
MAX_QUANTITY = 10  # anúncios com mais animais que isso são erro de cadastro
AGE_SENTINEL = 999  # valor usado pelo sistema de origem para "não preenchido"


def add_target(listings: pd.DataFrame) -> pd.DataFrame:
    """Cria a coluna `alvo`, com 1 para adoção rápida e 0 para as demais.

    Args:
        listings: anúncios com a coluna `adotado_rapido` (`Sim` ou `Nao`).

    Returns:
        Uma cópia dos anúncios, com a coluna `alvo`.

    Examples:
        >>> listings = pd.DataFrame({"adotado_rapido": ["Sim", "Nao"]})
        >>> add_target(listings)["alvo"].tolist()
        [1, 0]
    """
    listings = listings.copy()
    listings["alvo"] = listings["adotado_rapido"].map({"Sim": 1, "Nao": 0})
    return listings


def clean(listings: pd.DataFrame) -> pd.DataFrame:
    """Aplica as regras determinísticas de limpeza aos anúncios.

    O porte é normalizado, e os valores inválidos viram ausentes: idade
    negativa ou igual ao valor-sentinela, quantidade acima de `MAX_QUANTITY`
    e taxa de adoção acima de `MAX_ADOPTION_FEE`. Nenhuma linha é descartada,
    porque os demais atributos continuam úteis.

    Args:
        listings: anúncios no formato da base.

    Returns:
        Uma cópia dos anúncios, com as regras aplicadas.
    """
    listings = listings.copy()
    listings["porte"] = listings["porte"].str.capitalize()
    invalid_age = listings["idade_meses"].eq(AGE_SENTINEL) | listings["idade_meses"].lt(
        0
    )
    invalid_quantity = listings["quantidade"] > MAX_QUANTITY
    invalid_fee = listings["taxa_adocao"] > MAX_ADOPTION_FEE
    listings["idade_meses"] = listings["idade_meses"].mask(invalid_age)
    listings["quantidade"] = listings["quantidade"].mask(invalid_quantity)
    listings["taxa_adocao"] = listings["taxa_adocao"].mask(invalid_fee)
    _logger.info(
        "listings_cleaned",
        invalid_age=int(invalid_age.sum()),
        invalid_quantity=int(invalid_quantity.sum()),
        invalid_fee=int(invalid_fee.sum()),
    )
    return listings
