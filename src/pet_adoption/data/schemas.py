"""Schemas dos anúncios: o contrato dos dados brutos e o dos dados tratados."""

__all__ = ["RawListingSchema", "CleanListingSchema"]

import pandas as pd
import pandera.pandas as pa
from pandera.typing import Series

from pet_adoption.data.domain import (
    MAX_ADOPTION_FEE,
    MAX_LITTER_AGE_MONTHS,
    MAX_QUANTITY,
    SEXES,
    SIZES,
    SPECIES,
    YES_NO,
)


class RawListingSchema(pa.DataFrameModel):
    """Contrato com a fonte: o que a limpeza não tem como consertar.

    Os erros conhecidos, que a limpeza trata, são aceitos: a idade negativa ou
    igual ao valor-sentinela, o porte em maiúsculas, a quantidade e a taxa de
    adoção acima dos limites.
    """

    id_pet: Series[str] = pa.Field(unique=True)
    tipo: Series[str] = pa.Field(isin=SPECIES)
    raca: Series[str]
    cor: Series[str]
    porte: Series[str]
    sexo: Series[str] = pa.Field(isin=SEXES)
    idade_meses: Series[float]
    nome: Series[str] = pa.Field(nullable=True)
    vacinado: Series[str] = pa.Field(isin=YES_NO, nullable=True)
    vermifugado: Series[str] = pa.Field(isin=YES_NO, nullable=True)
    castrado: Series[str] = pa.Field(isin=YES_NO, nullable=True)
    taxa_adocao: Series[float] = pa.Field(ge=0, nullable=True)
    quantidade: Series[int] = pa.Field(ge=1)
    descricao: Series[str] = pa.Field(nullable=True)
    dias_desde_listagem: Series[float]
    adotado_rapido: Series[str] = pa.Field(isin=YES_NO)

    @pa.check("porte")
    @classmethod
    def known_size(cls, porte: "pd.Series[str]") -> "pd.Series[bool]":
        """O porte é um dos conhecidos, em qualquer capitalização."""
        return porte.str.capitalize().isin(SIZES)

    @pa.dataframe_check
    @classmethod
    def litter_of_puppies(cls, listings: pd.DataFrame) -> "pd.Series[bool]":
        """Mais de um animal no anúncio só com filhotes, uma ninhada."""
        return (
            listings["quantidade"].eq(1)
            | listings["quantidade"].gt(MAX_QUANTITY)
            | listings["idade_meses"].le(MAX_LITTER_AGE_MONTHS)
        )

    class Config:
        """Recusa colunas que o schema não declara."""

        strict = True


class CleanListingSchema(pa.DataFrameModel):
    """O resultado da limpeza: confere as regras aplicadas pelo nosso código."""

    porte: Series[str] = pa.Field(isin=SIZES)
    idade_meses: Series[float] = pa.Field(ge=0, nullable=True)
    # inteira quando nenhuma quantidade passa do limite; com decimais quando passa
    quantidade: Series[float] = pa.Field(
        ge=1, le=MAX_QUANTITY, nullable=True, coerce=True
    )
    taxa_adocao: Series[float] = pa.Field(ge=0, le=MAX_ADOPTION_FEE, nullable=True)
    alvo: Series[int] = pa.Field(isin=(0, 1))
