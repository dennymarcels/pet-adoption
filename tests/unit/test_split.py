"""Testes da separação entre treino e teste."""

import pandas as pd
import pytest
from conftest import ListingFactory

from pet_adoption.data.split import split


@pytest.fixture
def data(make_prepared_data: ListingFactory) -> pd.DataFrame:
    # 50 anúncios: 40 adotados rápido e 10 não
    return make_prepared_data(
        *[{"adotado_rapido": "Sim"}] * 40, *[{"adotado_rapido": "Nao"}] * 10
    )


def test_test_set_is_a_fifth_of_the_data(data: pd.DataFrame) -> None:
    train_data, test_data = split(data)
    assert (len(train_data), len(test_data)) == (40, 10)


def test_target_proportion_is_kept(data: pd.DataFrame) -> None:
    train_data, test_data = split(data)
    assert train_data["alvo"].mean() == test_data["alvo"].mean() == 0.8


def test_split_is_the_same_every_time(data: pd.DataFrame) -> None:
    first, _ = split(data)
    second, _ = split(data)
    assert first.index.tolist() == second.index.tolist()
