"""Constantes do domínio dos anúncios: fonte única para os schemas e a limpeza."""

__all__ = [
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

SPECIES = ("Cachorro", "Gato")
SEXES = ("Femea", "Macho")
SIZES = ("Pequeno", "Medio", "Grande")
YES_NO = ("Sim", "Nao")

AGE_SENTINEL = 999  # valor usado pelo sistema de origem para "não preenchido"
MAX_QUANTITY = 10  # anúncios com mais animais que isso são erro de cadastro
MAX_ADOPTION_FEE = 1000.0  # acima disso, erro de digitação
MAX_LITTER_AGE_MONTHS = 4  # mais de um animal no anúncio: só filhotes até esta idade

MAX_QUARANTINE_FRACTION = 0.05  # acima disso, o problema não é pontual: falha
