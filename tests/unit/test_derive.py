"""Testes dos atributos derivados dos campos de texto."""

import pandas as pd
import pytest
from conftest import ListingFactory
from hypothesis import given
from hypothesis import strategies as st

from pet_adoption.features.derive import add_derived_features


@pytest.mark.parametrize(("name", "expected"), [("Rex", 1), (None, 0)])
def test_has_name(
    make_listings: ListingFactory, name: str | None, expected: int
) -> None:
    listings = add_derived_features(make_listings({"nome": name}))
    assert listings["tem_nome"].tolist() == [expected]


@given(name=st.text(alphabet=" \t\n", max_size=5))
def test_blank_name_is_not_a_name(name: str) -> None:
    listings = pd.DataFrame({"nome": [name], "descricao": ["Dócil."]})
    assert add_derived_features(listings)["tem_nome"].tolist() == [0]


def test_missing_description_has_length_zero(make_listings: ListingFactory) -> None:
    listings = add_derived_features(make_listings({"descricao": None}))
    assert listings["tamanho_descricao"].tolist() == [0]
