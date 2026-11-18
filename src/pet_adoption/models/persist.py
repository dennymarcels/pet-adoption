"""Gravação e leitura do modelo treinado (provisório, até o registro de modelos)."""

__all__ = ["save_model", "load_model", "save_experiment"]

from pathlib import Path

import joblib
import structlog
import yaml
from sklearn.pipeline import Pipeline

from pet_adoption.config import ExperimentSettings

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


def save_experiment(experiment: ExperimentSettings, path: Path) -> None:
    """Grava o experimento usado no treino, já com as sobrescritas, em YAML.

    O arquivo é um experimento válido: lido de volta, repete o treino.

    Args:
        experiment: o experimento do treino.
        path: caminho do arquivo.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(experiment.model_dump(), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    _logger.info("experiment_saved", path=str(path))
