"""Formatos esperados dos modelos, como interfaces."""

__all__ = ["SupportsPredictProba"]

from typing import Protocol

import numpy as np
import pandas as pd
from numpy.typing import NDArray


class SupportsPredictProba(Protocol):
    """Qualquer modelo que calcule as probabilidades de cada classe."""

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        """Calcula, para cada linha, a probabilidade de cada classe."""
        ...
