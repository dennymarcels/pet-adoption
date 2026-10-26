"""Gravação e leitura do modelo treinado (provisório, até o registro de modelos)."""

__all__ = ["save_model", "load_model"]

from pathlib import Path

import joblib
import structlog
from sklearn.pipeline import Pipeline

_logger = structlog.get_logger(__name__)


def save_model(model: Pipeline, path: Path) -> None:
    """Grava o modelo treinado num arquivo, criando a pasta se preciso.

    Args:
        model: o pipeline treinado.
        path: caminho do arquivo.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    _logger.info("model_saved", path=str(path))


def load_model(path: Path) -> Pipeline:
    """Lê um modelo gravado com `save_model`.

    Args:
        path: caminho do arquivo.

    Returns:
        O pipeline treinado.
    """
    model: Pipeline = joblib.load(path)
    _logger.info("model_loaded", path=str(path))
    return model
