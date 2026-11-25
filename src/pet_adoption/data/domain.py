"""Constantes do domínio dos anúncios: fonte única para a validação e a limpeza."""

__all__ = [
    "Species",
    "Sex",
    "Size",
    "YesNo",
    "SPECIES",
    "SEXES",
    "SIZES",
    "YES_NO",
    "AGE_SENTINEL",
    "MAX_QUANTITY",
    "MAX_ADOPTION_FEE",
    "MAX_LITTER_AGE_MONTHS",
    "MAX_QUARANTINE_FRACTION",
]

from typing import Literal, get_args

# as categorias, como tipos: a API valida o anúncio por eles; as tuplas saem
# deles, para os schemas das tabelas
Species = Literal["Cachorro", "Gato"]
Sex = Literal["Femea", "Macho"]
Size = Literal["Pequeno", "Medio", "Grande"]
YesNo = Literal["Sim", "Nao"]

SPECIES: tuple[str, ...] = get_args(Species)
SEXES: tuple[str, ...] = get_args(Sex)
SIZES: tuple[str, ...] = get_args(Size)
YES_NO: tuple[str, ...] = get_args(YesNo)

AGE_SENTINEL = 999  # valor usado pelo sistema de origem para "não preenchido"
MAX_QUANTITY = 10  # anúncios com mais animais que isso são erro de cadastro
MAX_ADOPTION_FEE = 1000.0  # acima disso, erro de digitação
MAX_LITTER_AGE_MONTHS = 4  # mais de um animal no anúncio: só filhotes até esta idade

MAX_QUARANTINE_FRACTION = 0.05  # acima disso, o problema não é pontual: falha
