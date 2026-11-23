"""Testes do alvo."""

from conftest import ListingFactory

from pet_adoption.data.clean import add_target


def test_add_target_maps_yes_and_no(make_listings: ListingFactory) -> None:
    listings = make_listings({"adotado_rapido": "Sim"}, {"adotado_rapido": "Nao"})
    assert add_target(listings)["alvo"].tolist() == [1, 0]
