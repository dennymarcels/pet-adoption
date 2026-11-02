"""Atributos derivados dos campos de texto."""

__all__ = ["add_derived_features"]

import pandas as pd


def add_derived_features(listings: pd.DataFrame) -> pd.DataFrame:
    """Cria os atributos `tem_nome` e `tamanho_descricao`.

    Um nome ausente, vazio ou só com espaços não conta como nome.

    Args:
        listings: anúncios com as colunas `nome` e `descricao`.

    Returns:
        Uma cópia dos anúncios, com os 2 atributos novos.
    """
    listings = listings.copy()
    # um nome vazio ou só com espaços não conta como nome
    listings["tem_nome"] = listings["nome"].fillna("").str.strip().ne("").astype(int)
    listings["tamanho_descricao"] = listings["descricao"].fillna("").str.len()
    return listings
