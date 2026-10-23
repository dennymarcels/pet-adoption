"""Colunas usadas pelo modelo e a coluna do alvo."""

__all__ = [
    "NUMERIC_WITH_MISSING",
    "NUMERIC_FEATURES",
    "HEALTH_FEATURES",
    "CATEGORICAL_FEATURES",
    "FEATURES",
    "TARGET",
]

NUMERIC_WITH_MISSING = ["idade_meses", "taxa_adocao", "quantidade"]
NUMERIC_FEATURES = ["tem_nome", "tamanho_descricao"]
HEALTH_FEATURES = ["vacinado", "vermifugado", "castrado"]
CATEGORICAL_FEATURES = ["tipo", "raca", "cor", "porte", "sexo"]

FEATURES = (
    NUMERIC_WITH_MISSING + NUMERIC_FEATURES + HEALTH_FEATURES + CATEGORICAL_FEATURES
)
TARGET = "alvo"
