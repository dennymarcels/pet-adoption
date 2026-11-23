"""O alvo do modelo, criado a partir da coluna da base."""

__all__ = ["add_target"]

import pandas as pd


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
