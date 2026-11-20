import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pet_adoption.config import get_settings, load_experiment
from pet_adoption.data.clean import add_target, clean
from pet_adoption.data.extract import load_listings
from pet_adoption.data.split import split
from pet_adoption.features.columns import FEATURES
from pet_adoption.features.derive import add_derived_features
from pet_adoption.models.evaluate import evaluate
from pet_adoption.models.predict import predict_proba
from pet_adoption.models.train import train

FIXTURES = Path(__file__).parent / "fixtures"
# a entrada que gerou as saídas do notebook: uma cópia fixa, porque os dados
# versionados no DVC mudam a cada extração
LISTINGS = FIXTURES / "listings.csv"

# compara o pipeline com as saídas do notebook: um teste de regressão, mais lento
pytestmark = [pytest.mark.integration, pytest.mark.slow]

# o anúncio de exemplo da Seção 10 do notebook
NEW_LISTING = pd.DataFrame(
    [
        {
            "tipo": "Cachorro",
            "raca": "Vira-lata",
            "cor": "Caramelo",
            "porte": "MEDIO",
            "sexo": "Macho",
            "idade_meses": 4,
            "nome": "Rex",
            "vacinado": "Sim",
            "vermifugado": "Sim",
            "castrado": None,
            "taxa_adocao": 50.0,
            "quantidade": 1,
            "descricao": (
                "Filhote brincalhão, ideal para famílias com espaço para correr."
            ),
        }
    ]
)


def prepare_data() -> pd.DataFrame:
    return add_derived_features(clean(add_target(load_listings(LISTINGS))))


def test_clean_data_matches_notebook() -> None:
    expected = pd.read_csv(FIXTURES / "clean_data.csv")
    pd.testing.assert_frame_equal(prepare_data(), expected, check_dtype=False)


def test_model_matches_notebook() -> None:
    train_data, test_data = split(prepare_data())
    model = train(train_data, load_experiment(get_settings().paths.experiment))

    expected_predictions = pd.read_csv(FIXTURES / "test_predictions.csv")
    assert list(test_data["id_pet"]) == list(expected_predictions["id_pet"])
    np.testing.assert_allclose(
        model.predict_proba(test_data[FEATURES])[:, 1], expected_predictions["proba"]
    )

    expected_metrics = json.loads((FIXTURES / "metrics.json").read_text())
    metrics = evaluate(model, test_data)
    for name, value in metrics.items():
        assert value == pytest.approx(expected_metrics[name])

    new_listing_proba = predict_proba(model, NEW_LISTING)[0]
    assert new_listing_proba == pytest.approx(expected_metrics["new_listing_proba"])
