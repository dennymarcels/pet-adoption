"""Predição para anúncios novos."""

__all__ = ["predict_proba"]

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from pet_adoption.data.clean import clean
from pet_adoption.features.columns import FEATURES
from pet_adoption.features.derive import add_derived_features
from pet_adoption.models.protocols import SupportsPredictProba


def predict_proba(
    model: SupportsPredictProba, listings: pd.DataFrame
) -> NDArray[np.float64]:
    """Calcula a probabilidade de adoção rápida de cada anúncio.

    Aplica aos anúncios as mesmas regras de limpeza e os mesmos atributos do
    treino, antes da predição.

    Args:
        model: modelo treinado, com o método `predict_proba`.
        listings: anúncios no formato da base, sem o alvo.

    Returns:
        A probabilidade de adoção em até 30 dias, uma por anúncio.
    """
    prepared = add_derived_features(clean(listings))
    return model.predict_proba(prepared[FEATURES])[:, 1]
