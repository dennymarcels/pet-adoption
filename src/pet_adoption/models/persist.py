"""Gravação e leitura do modelo treinado (provisório, até o registro de modelos)."""

__all__ = ["save_model", "load_model"]

from pathlib import Path

import joblib
from sklearn.pipeline import Pipeline


def save_model(model: Pipeline, path: Path) -> None:
    """Grava o modelo treinado num arquivo, criando a pasta se preciso.

    Args:
        model: o pipeline treinado.
        path: caminho do arquivo.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)


def load_model(path: Path) -> Pipeline:
    """Lê um modelo gravado com `save_model`.

    Args:
        path: caminho do arquivo.

    Returns:
        O pipeline treinado.
    """
    return joblib.load(path)
