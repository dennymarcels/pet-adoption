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


def build_model():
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


def train(train_data):
    model = build_model()
    model.fit(train_data[FEATURES], train_data[TARGET])
    return model
