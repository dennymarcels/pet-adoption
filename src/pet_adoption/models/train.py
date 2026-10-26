"""Montagem e treino do modelo."""

__all__ = ["build_model", "train"]

import pandas as pd
import structlog
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from pet_adoption.features.columns import (
    CATEGORICAL_FEATURES,
    FEATURES,
    HEALTH_FEATURES,
    NUMERIC_FEATURES,
    NUMERIC_WITH_MISSING,
    TARGET,
)

_logger = structlog.get_logger(__name__)


def build_model() -> Pipeline:
    """Monta o pipeline do modelo, ainda sem treino.

    O pré-processamento imputa os numéricos pela mediana, com um indicador de
    ausência, trata a ausência nos campos de saúde como uma categoria própria e
    codifica os categóricos; o estimador é a regressão logística, o modelo
    escolhido no notebook.

    Returns:
        O pipeline de pré-processamento e modelo.
    """
    preprocessor = ColumnTransformer(
        [
            (
                "numeric_with_missing",
                Pipeline(
                    [
                        (
                            "imputer",
                            SimpleImputer(strategy="median", add_indicator=True),
                        ),
                        ("scaler", StandardScaler()),
                    ]
                ),
                NUMERIC_WITH_MISSING,
            ),
            ("numeric", StandardScaler(), NUMERIC_FEATURES),
            (
                "health",
                Pipeline(
                    [
                        (
                            "imputer",
                            SimpleImputer(
                                strategy="constant", fill_value="Nao_informado"
                            ),
                        ),
                        (
                            "encoder",
                            OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                        ),
                    ]
                ),
                HEALTH_FEATURES,
            ),
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ]
    )
    return Pipeline(
        [
            ("preprocessing", preprocessor),
            ("model", LogisticRegression(max_iter=2000)),
        ]
    )


def train(train_data: pd.DataFrame) -> Pipeline:
    """Treina o modelo com os dados de treino.

    Args:
        train_data: dados de treino, tratados, com os atributos e o alvo.

    Returns:
        O pipeline treinado.
    """
    model = build_model()
    model.fit(train_data[FEATURES], train_data[TARGET])
    _logger.info("model_trained", rows=len(train_data))
    return model
