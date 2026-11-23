"""Montagem e treino do modelo."""

__all__ = ["build_cleaning", "build_model", "train"]

from typing import Any

import pandas as pd
import structlog
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.svm import SVC

from pet_adoption.config import ExperimentSettings
from pet_adoption.data.domain import AGE_SENTINEL, MAX_ADOPTION_FEE, MAX_QUANTITY
from pet_adoption.features.columns import (
    CATEGORICAL_FEATURES,
    HEALTH_FEATURES,
    INPUT_COLUMNS,
    NUMERIC_FEATURES,
    NUMERIC_WITH_MISSING,
    TARGET,
)
from pet_adoption.features.transformers import (
    HasText,
    InvalidToMissing,
    TextCapitalizer,
    TextLength,
)

_logger = structlog.get_logger(__name__)

# o estimador de cada modelo do experimento, pelo nome, com a semente
_ESTIMATORS = {
    "dummy": DummyClassifier,
    "logistic_regression": LogisticRegression,
    "random_forest": RandomForestClassifier,
    "extra_trees": ExtraTreesClassifier,
    "hist_gradient_boosting": HistGradientBoostingClassifier,
}


# as colunas do anúncio que a limpeza não muda
_UNCHANGED_COLUMNS = [
    "tipo",
    "raca",
    "cor",
    "sexo",
    "vacinado",
    "vermifugado",
    "castrado",
]


def build_cleaning() -> ColumnTransformer:
    """Monta a limpeza do anúncio bruto, o primeiro passo do modelo.

    Cada regra é um transformador, aplicado às colunas dela: os valores
    inválidos da idade, da quantidade e da taxa viram ausentes, o porte é
    normalizado, e o nome e a descrição dão os atributos derivados. As colunas
    fora do contrato de entrada são descartadas, e a saída é uma tabela do
    pandas, com os nomes dos atributos.

    Returns:
        A limpeza, ainda sem ajuste.
    """
    return ColumnTransformer(
        [
            ("age", InvalidToMissing(sentinel=AGE_SENTINEL), ["idade_meses"]),
            ("quantity", InvalidToMissing(maximum=MAX_QUANTITY), ["quantidade"]),
            ("fee", InvalidToMissing(maximum=MAX_ADOPTION_FEE), ["taxa_adocao"]),
            ("size", TextCapitalizer(), ["porte"]),
            ("has_name", HasText(), ["nome"]),
            ("description_length", TextLength(), ["descricao"]),
            ("unchanged", "passthrough", _UNCHANGED_COLUMNS),
        ],
        # os atributos com o nome da coluna, sem o do transformador na frente
        verbose_feature_names_out=False,
    ).set_output(transform="pandas")


def build_model(experiment: ExperimentSettings) -> Pipeline:
    """Monta o pipeline do modelo, ainda sem treino.

    O modelo recebe o anúncio bruto: a limpeza vem primeiro. O
    pré-processamento imputa os numéricos pela mediana, com um indicador de
    ausência, trata a ausência nos campos de saúde como uma categoria própria e
    codifica os categóricos; o estimador é o do experimento, com os
    hiperparâmetros dele e a semente.

    Args:
        experiment: o modelo, com os hiperparâmetros, e a semente.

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
            ("cleaning", build_cleaning()),
            ("preprocessing", preprocessor),
            ("model", _estimator(experiment)),
        ]
    )


def _estimator(experiment: ExperimentSettings) -> Any:
    """Cria o estimador do experimento, com os hiperparâmetros e a semente."""
    hyperparameters = experiment.model.model_dump(exclude={"name"})
    match experiment.model.name:
        case "knn":
            # o KNN não tem nada aleatório: não recebe a semente
            return KNeighborsClassifier(**hyperparameters)
        case "svm":
            # o SVM não dá probabilidades: a calibração as aprende dentro do
            # treino, como no notebook (ensemble=False: um modelo só, no fim)
            return CalibratedClassifierCV(
                SVC(**hyperparameters, random_state=experiment.seed), ensemble=False
            )
        case name:
            return _ESTIMATORS[name](**hyperparameters, random_state=experiment.seed)


def train(train_data: pd.DataFrame, experiment: ExperimentSettings) -> Pipeline:
    """Treina o modelo do experimento com os dados de treino.

    Args:
        train_data: anúncios de treino, com os campos do contrato de entrada e
            o alvo.
        experiment: o modelo, com os hiperparâmetros, e a semente.

    Returns:
        O pipeline treinado.
    """
    model = build_model(experiment)
    model.fit(train_data[INPUT_COLUMNS], train_data[TARGET])
    _logger.info(
        "model_trained",
        rows=len(train_data),
        model=experiment.model.name,
        seed=experiment.seed,
    )
    return model
