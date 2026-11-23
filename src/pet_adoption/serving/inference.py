"""Interface de inferência: o modelo do registro, conferido, e as probabilidades.

O modelo só vem do registro do MLflow, pelo alias, e não de um arquivo local:
o artefato é baixado, o hash dele é conferido com o gravado na versão, e só
então ele é lido, com a lista de tipos confiáveis do projeto. O módulo não
importa o treino, a busca nem a avaliação.
"""

__all__ = [
    "ModelIntegrityError",
    "InferenceModel",
    "download_model_file",
    "load_inference_model",
]

import tempfile
from dataclasses import dataclass
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import structlog
from mlflow import MlflowClient
from numpy.typing import NDArray
from sklearn.pipeline import Pipeline

from pet_adoption.models.persist import (
    MODEL_FILE,
    MODEL_SHA256_TAG,
    file_sha256,
    load_model,
)

_logger = structlog.get_logger(__name__)


class ModelIntegrityError(Exception):
    """O artefato baixado do registro não confere com o hash gravado na versão."""


@dataclass(frozen=True)
class InferenceModel:
    """O modelo carregado do registro, pronto para calcular as probabilidades.

    Attributes:
        pipeline: o modelo, com a limpeza, o pré-processamento e o estimador.
        name: o nome do modelo no registro.
        version: a versão carregada.
    """

    pipeline: Pipeline
    name: str
    version: str

    def predict_proba(self, listings: pd.DataFrame) -> NDArray[np.float64]:
        """Calcula a probabilidade de adoção rápida de cada anúncio bruto.

        Args:
            listings: anúncios com os campos do contrato de entrada; as outras
                colunas são ignoradas.

        Returns:
            A probabilidade de adoção em até 30 dias, uma por anúncio.
        """
        probabilities: NDArray[np.float64] = self.pipeline.predict_proba(listings)
        return probabilities[:, 1]


def download_model_file(
    tracking_uri: str, model_name: str, version: str, folder: Path
) -> Path:
    """Baixa o arquivo do modelo de uma versão do registro, como o servidor o guarda.

    Args:
        tracking_uri: o endereço do servidor do MLflow.
        model_name: o nome do modelo no registro.
        version: a versão.
        folder: a pasta para onde o arquivo vai.

    Returns:
        O caminho do arquivo baixado.
    """
    client = MlflowClient(tracking_uri)
    location = client.get_model_version_download_uri(model_name, version)
    return Path(
        mlflow.artifacts.download_artifacts(
            artifact_uri=f"{location}/{MODEL_FILE}",
            dst_path=str(folder),
            tracking_uri=tracking_uri,
        )
    )


def load_inference_model(
    tracking_uri: str, model_name: str, alias: str = "champion"
) -> InferenceModel:
    """Carrega do registro a versão do modelo apontada pelo alias, conferida pelo hash.

    Chame uma vez, na inicialização de quem prevê: um erro aparece logo, e não
    na primeira predição.

    Args:
        tracking_uri: o endereço do servidor do MLflow.
        model_name: o nome do modelo no registro.
        alias: o alias da versão; por padrão, o modelo em produção.

    Returns:
        O modelo carregado, com o nome e a versão.

    Raises:
        ModelIntegrityError: se a versão não tiver o hash, ou se o artefato
            baixado não conferir com ele.
        mlflow.exceptions.MlflowException: se o servidor não responder ou o
            alias não existir.
    """
    client = MlflowClient(tracking_uri)
    version = client.get_model_version_by_alias(model_name, alias)
    expected = version.tags.get(MODEL_SHA256_TAG)
    if expected is None:
        raise ModelIntegrityError(
            f"A versão {version.version} de {model_name!r} não tem o hash do "
            f"artefato (a tag {MODEL_SHA256_TAG}): registre-a de novo pela "
            "etapa evaluate."
        )
    with tempfile.TemporaryDirectory() as folder:
        path = download_model_file(
            tracking_uri, model_name, version.version, Path(folder)
        )
        found = file_sha256(path)
        if found != expected:
            raise ModelIntegrityError(
                f"O artefato da versão {version.version} de {model_name!r} não "
                f"confere com o hash registrado: esperado {expected}, "
                f"encontrado {found}."
            )
        pipeline = load_model(path)
    _logger.info(
        "registered_model_loaded",
        model=model_name,
        alias=alias,
        version=version.version,
    )
    return InferenceModel(pipeline, model_name, str(version.version))
