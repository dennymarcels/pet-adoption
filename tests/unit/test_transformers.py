"""Testes dos transformadores da limpeza e dos atributos derivados."""

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st
from sklearn.base import BaseEstimator, clone
from sklearn.utils.estimator_checks import parametrize_with_checks

from pet_adoption.data.domain import AGE_SENTINEL, MAX_QUANTITY
from pet_adoption.features.transformers import (
    HasText,
    InvalidToMissing,
    TextCapitalizer,
    TextLength,
)


# as conferências oficiais do scikit-learn: os parâmetros, o clone, o ajuste,
# os nomes das colunas, a gravação e a leitura, entre outras
@parametrize_with_checks(
    [
        InvalidToMissing(maximum=MAX_QUANTITY, sentinel=AGE_SENTINEL),
        TextCapitalizer(),
        HasText(),
        TextLength(),
    ]
)
def test_transformer_follows_the_scikit_learn_api(
    estimator: BaseEstimator, check: Callable[[BaseEstimator], None]
) -> None:
    check(estimator)


def transform(transformer: BaseEstimator, values: list[Any]) -> list[Any]:
    """Aplica o transformador a uma coluna e devolve a coluna transformada."""
    column = pd.DataFrame({"column": values})
    result: list[Any] = transformer.fit_transform(column)[:, 0].tolist()
    return result


@pytest.mark.parametrize(
    ("transformer", "value"),
    [
        (InvalidToMissing(), -1.0),
        (InvalidToMissing(maximum=MAX_QUANTITY), MAX_QUANTITY + 1),
        (InvalidToMissing(sentinel=AGE_SENTINEL), AGE_SENTINEL),
    ],
    ids=["negative", "above-maximum", "sentinel"],
)
def test_invalid_value_becomes_missing(
    transformer: InvalidToMissing, value: float
) -> None:
    assert np.isnan(transform(transformer, [value])).all()


@pytest.mark.parametrize("value", [0.0, 5.0, MAX_QUANTITY])
def test_valid_value_is_kept(value: float) -> None:
    transformer = InvalidToMissing(maximum=MAX_QUANTITY, sentinel=AGE_SENTINEL)
    assert transform(transformer, [value]) == [value]


@given(ages=st.lists(st.floats(allow_nan=False, allow_infinity=False), min_size=1))
def test_age_never_stays_negative_or_sentinel(ages: list[float]) -> None:
    cleaned = pd.Series(transform(InvalidToMissing(sentinel=AGE_SENTINEL), ages))
    assert not (cleaned.dropna().lt(0) | cleaned.dropna().eq(AGE_SENTINEL)).any()


def test_limits_are_parameters_shown_in_the_repr() -> None:
    transformer = InvalidToMissing(maximum=MAX_QUANTITY)

    assert repr(transformer) == "InvalidToMissing(maximum=10)"
    assert clone(transformer).get_params() == {"maximum": 10, "sentinel": None}


@pytest.mark.parametrize("size", ["MEDIO", "medio", "Medio"])
def test_text_is_capitalized(size: str) -> None:
    assert transform(TextCapitalizer(), [size]) == ["Medio"]


def test_missing_text_stays_missing() -> None:
    assert pd.isna(transform(TextCapitalizer(), [None])).all()


@pytest.mark.parametrize(
    ("name", "has_name"),
    [("Rex", 1.0), ("", 0.0), ("   ", 0.0), (None, 0.0)],
    ids=["name", "empty", "spaces", "missing"],
)
def test_has_text_ignores_empty_names(name: str | None, has_name: float) -> None:
    assert transform(HasText(), [name]) == [has_name]


def test_text_length_counts_the_characters() -> None:
    assert transform(TextLength(), ["Dócil.", "", None]) == [6.0, 0.0, 0.0]


def test_derived_features_are_named_after_the_column() -> None:
    listings = pd.DataFrame({"nome": ["Rex"], "descricao": ["Dócil."]})

    has_text = HasText().set_output(transform="pandas").fit(listings[["nome"]])
    length = TextLength().fit(listings[["descricao"]])

    assert has_text.transform(listings[["nome"]]).columns.tolist() == ["tem_nome"]
    assert length.get_feature_names_out().tolist() == ["tamanho_descricao"]
