"""Separação dos dados em treino e teste."""

__all__ = ["split"]

import pandas as pd
from sklearn.model_selection import train_test_split

_TEST_SIZE = 0.2  # fração reservada para a avaliação final
_RANDOM_STATE = 42  # semente da separação entre treino e teste


def split(data: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separa os dados em treino e teste, mantendo a proporção do alvo.

    Args:
        data: anúncios tratados, com a coluna `alvo`.

    Returns:
        Os dados de treino e os de teste, nessa ordem.
    """
    train_index, test_index = train_test_split(
        data.index,
        test_size=_TEST_SIZE,
        stratify=data["alvo"],
        random_state=_RANDOM_STATE,
    )
    return data.loc[train_index], data.loc[test_index]
