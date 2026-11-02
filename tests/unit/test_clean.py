"""Testes do alvo e das regras de limpeza."""

import pandas as pd
import pytest
from conftest import ListingFactory
from hypothesis import given
from hypothesis import strategies as st
from structlog.testing import capture_logs

from pet_adoption.data.clean import add_target, clean
from pet_adoption.data.domain import AGE_SENTINEL, MAX_ADOPTION_FEE, MAX_QUANTITY


def test_add_target_maps_yes_and_no(make_listings: ListingFactory) -> None:
    listings = make_listings({"adotado_rapido": "Sim"}, {"adotado_rapido": "Nao"})
    assert add_target(listings)["alvo"].tolist() == [1, 0]


@pytest.mark.parametrize("age", [-1.0, float(AGE_SENTINEL)])
def test_invalid_age_becomes_missing(make_listings: ListingFactory, age: float) -> None:
    assert clean(make_listings({"idade_meses": age}))["idade_meses"].isna().all()


@pytest.mark.parametrize("age", [0.0, 24.0])
def test_valid_age_is_kept(make_listings: ListingFactory, age: float) -> None:
    assert clean(make_listings({"idade_meses": age}))["idade_meses"].tolist() == [age]


@pytest.mark.parametrize(
    ("column", "value"),
    [("quantidade", MAX_QUANTITY + 1), ("taxa_adocao", MAX_ADOPTION_FEE + 1)],
)
def test_value_above_limit_becomes_missing(
    make_listings: ListingFactory, column: str, value: float
) -> None:
    assert clean(make_listings({column: value}))[column].isna().all()


@pytest.mark.parametrize("size", ["MEDIO", "medio", "Medio"])
def test_size_is_capitalized(make_listings: ListingFactory, size: str) -> None:
    assert clean(make_listings({"porte": size}))["porte"].tolist() == ["Medio"]


@given(ages=st.lists(st.floats(allow_nan=False, allow_infinity=False), min_size=1))
def test_clean_never_leaves_negative_or_sentinel_age(ages: list[float]) -> None:
    listings = pd.DataFrame(
        {"idade_meses": ages, "porte": "Medio", "quantidade": 1, "taxa_adocao": 0.0}
    )
    cleaned = clean(listings)["idade_meses"].dropna()
    assert not (cleaned.lt(0) | cleaned.eq(AGE_SENTINEL)).any()


def test_cleaning_logs_how_many_values_became_missing(
    make_listings: ListingFactory,
) -> None:
    listings = make_listings(
        {"idade_meses": -1.0}, {"idade_meses": 999.0, "quantidade": 11}
    )

    with capture_logs() as logs:
        clean(listings)

    assert logs == [
        {
            "event": "listings_cleaned",
            "log_level": "info",
            "invalid_age": 2,
            "invalid_quantity": 1,
            "invalid_fee": 0,
        }
    ]
