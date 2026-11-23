"""Colunas do anúncio que o modelo recebe, as que ele usa e a coluna do alvo."""

__all__ = [
    "INPUT_COLUMNS",
    "NUMERIC_WITH_MISSING",
    "NUMERIC_FEATURES",
    "HEALTH_FEATURES",
    "CATEGORICAL_FEATURES",
    "FEATURES",
    "TARGET",
]

# o contrato de entrada: os campos que existem na publicação do anúncio, sem a
# identificação, o alvo e dias_desde_listagem, que só se conhece depois dela
INPUT_COLUMNS = [
    "tipo",
    "raca",
    "cor",
    "porte",
    "sexo",
    "idade_meses",
    "nome",
    "vacinado",
    "vermifugado",
    "castrado",
    "taxa_adocao",
    "quantidade",
    "descricao",
]

# os atributos que o pré-processamento recebe, depois da limpeza
NUMERIC_WITH_MISSING = ["idade_meses", "taxa_adocao", "quantidade"]
NUMERIC_FEATURES = ["tem_nome", "tamanho_descricao"]
HEALTH_FEATURES = ["vacinado", "vermifugado", "castrado"]
CATEGORICAL_FEATURES = ["tipo", "raca", "cor", "porte", "sexo"]

FEATURES = (
    NUMERIC_WITH_MISSING + NUMERIC_FEATURES + HEALTH_FEATURES + CATEGORICAL_FEATURES
)
TARGET = "alvo"
