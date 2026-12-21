"""Testes do contrato de entrada da API aplicado a uma tabela de anúncios."""

from conftest import ListingFactory

from pet_adoption.serving.schemas import accepted_by_contract


def test_the_contract_refuses_the_registration_errors(
    make_listings: ListingFactory,
) -> None:
    listings = make_listings(
        {},
        {"vacinado": None},
        {"tipo": "Papagaio"},
        {"taxa_adocao": -5.0},
    ).set_index("id_pet")

    accepted = accepted_by_contract(listings)

    assert accepted.tolist() == [True, True, False, False]
    assert accepted.index.equals(listings.index)
