"""Testes da predição para anúncios novos."""

import numpy as np
from conftest import ListingFactory
from pytest_mock import MockerFixture

from pet_adoption.features.columns import FEATURES
from pet_adoption.models.predict import predict_proba


def test_model_receives_the_listings_cleaned_and_derived(
    mocker: MockerFixture, make_listings: ListingFactory
) -> None:
    model = mocker.Mock()
    model.predict_proba.return_value = np.array([[0.4, 0.6]])
    listings = make_listings({"porte": "GRANDE", "idade_meses": 999.0, "nome": None})

    probabilities = predict_proba(model, listings)

    features = model.predict_proba.call_args.args[0]
    assert list(features.columns) == FEATURES
    assert features["porte"].tolist() == ["Grande"]
    assert features["idade_meses"].isna().all()
    assert features["tem_nome"].tolist() == [0]
    assert probabilities.tolist() == [0.6]
