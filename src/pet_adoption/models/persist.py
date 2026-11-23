"""Gravação, leitura e hash do modelo treinado, com o `skops`, e o experimento."""

__all__ = [
    "TRUSTED_TYPES",
    "MODEL_FILE",
    "MODEL_SHA256_TAG",
    "save_model",
    "load_model",
    "file_sha256",
    "save_experiment",
]

import hashlib
from pathlib import Path

import skops.io
import structlog
import yaml
from sklearn.pipeline import Pipeline

from pet_adoption.config import ExperimentSettings

_logger = structlog.get_logger(__name__)

# o skops só lê os tipos que conhece; o projeto confia nos que os seus modelos
# guardam, porque ele mesmo os treina: os transformadores da limpeza, os tipos de
# dados do NumPy, as árvores do random forest e do Extra Trees, as do Gradient
# Boosting por histograma, a busca dos vizinhos do KNN, que monta uma árvore com
# a distância euclidiana quando há poucos atributos, e a calibração do SVM; a
# lista é do código, e não do arquivo lido, e cresce com cada tipo novo
TRUSTED_TYPES = [
    "pet_adoption.features.transformers.HasText",
    "pet_adoption.features.transformers.InvalidToMissing",
    "pet_adoption.features.transformers.TextCapitalizer",
    "pet_adoption.features.transformers.TextLength",
    "numpy.dtype",
    "sklearn.tree._tree.Tree",
    "sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor",
    "sklearn.neighbors._kd_tree.KDTree",
    "sklearn.metrics._dist_metrics.EuclideanDistance64",
    "sklearn.calibration._CalibratedClassifier",
    "sklearn.calibration._SigmoidCalibration",
]

# o arquivo do modelo dentro do artefato do MLflow, gravado com o skops
MODEL_FILE = "model.skops"
# a tag da versão do registro com o SHA-256 desse arquivo, conferido na leitura
MODEL_SHA256_TAG = "model_sha256"


def save_model(model: Pipeline, path: Path) -> None:
    """Grava o modelo treinado num arquivo do `skops`, criando a pasta se preciso.

    Args:
        model: o pipeline treinado.
        path: caminho do arquivo.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    skops.io.dump(model, path)
    _logger.info("model_saved", path=str(path))


def load_model(path: Path) -> Pipeline:
    """Lê um modelo gravado com `save_model`, aceitando só os tipos confiáveis.

    Args:
        path: caminho do arquivo.

    Returns:
        O pipeline treinado.

    Raises:
        skops.io.exceptions.UntrustedTypesFoundException: se o arquivo tiver um
            tipo fora de `TRUSTED_TYPES`.
    """
    model: Pipeline = skops.io.load(path, trusted=TRUSTED_TYPES)
    _logger.info("model_loaded", path=str(path))
    return model


def file_sha256(path: Path) -> str:
    """Calcula o SHA-256 do conteúdo de um arquivo, para conferir a integridade dele.

    Args:
        path: caminho do arquivo.

    Returns:
        O hash, em hexadecimal.
    """
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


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
