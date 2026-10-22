MAX_ADOPTION_FEE = 1000.0  # acima disso, erro de digitação
MAX_QUANTITY = 10  # anúncios com mais animais que isso são erro de cadastro
AGE_SENTINEL = 999  # valor usado pelo sistema de origem para "não preenchido"


def add_target(listings):
    listings = listings.copy()
    listings["alvo"] = listings["adotado_rapido"].map({"Sim": 1, "Nao": 0})
    return listings


def clean(listings):
    listings = listings.copy()
    listings["porte"] = listings["porte"].str.capitalize()
    invalid_age = listings["idade_meses"].eq(AGE_SENTINEL) | listings["idade_meses"].lt(
        0
    )
    listings["idade_meses"] = listings["idade_meses"].mask(invalid_age)
    listings["quantidade"] = listings["quantidade"].mask(
        listings["quantidade"] > MAX_QUANTITY
    )
    listings["taxa_adocao"] = listings["taxa_adocao"].mask(
        listings["taxa_adocao"] > MAX_ADOPTION_FEE
    )
    return listings
