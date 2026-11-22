"""Rastreamento das avaliações do modelo no MLflow."""

__all__ = ["file_md5", "log_evaluation"]

import hashlib
import warnings
from pathlib import Path

import mlflow
import pandas as pd
import structlog
from mlflow.models import infer_signature
from sklearn.pipeline import Pipeline

from pet_adoption.config import MlflowSettings, load_experiment
from pet_adoption.features.columns import FEATURES

_logger = structlog.get_logger(__name__)

# quantos anúncios do teste vão com o modelo, como exemplo de entrada
_EXAMPLE_ROWS = 3

# o skops, o formato do MLflow para o scikit-learn, só lê os tipos que conhece;
# o projeto confia nos que os seus modelos guardam, porque ele mesmo os treina:
# os tipos de dados do NumPy e as árvores do random forest
_TRUSTED_TYPES = ["numpy.dtype", "sklearn.tree._tree.Tree"]


def file_md5(path: Path) -> str:
    """Calcula o MD5 do conteúdo de um arquivo, como o DVC no `.dvc` e no `dvc.lock`.

    Args:
        path: caminho do arquivo.

    Returns:
        O hash, em hexadecimal.
    """
    with path.open("rb") as file:
        return hashlib.file_digest(file, "md5").hexdigest()


def log_evaluation(
    settings: MlflowSettings,
    model: Pipeline,
    metrics: dict[str, float],
    test_data: pd.DataFrame,
    *,
    model_path: Path,
    data_path: Path,
) -> str:
    """Registra uma avaliação do modelo como uma execução no MLflow.

    A execução guarda o experimento do treino (os parâmetros e o arquivo), as
    métricas, o modelo, com a assinatura e um exemplo de entrada, e o hash dos
    dados brutos e o do modelo, que a ligam às versões do DVC.

    Args:
        settings: o endereço do servidor e o nome do experimento do MLflow.
        model: o pipeline treinado.
        metrics: as métricas do conjunto de teste.
        test_data: os dados de teste, tratados.
        model_path: caminho do modelo gravado pelo treino, com o experimento
            ao lado, na extensão `.yaml`.
        data_path: caminho dos dados brutos que deram origem ao treino.

    Returns:
        O identificador da execução no MLflow.
    """
    experiment_path = model_path.with_suffix(".yaml")
    experiment = load_experiment(experiment_path)
    features = test_data[FEATURES]
    # a assinatura vem do teste inteiro, para incluir os campos que podem faltar
    with warnings.catch_warnings():
        # as colunas inteiras são atributos derivados, que nunca faltam: o aviso
        # do MLflow sobre inteiros com valores ausentes não se aplica
        warnings.filterwarnings("ignore", message="Hint: Inferred schema contains int")
        signature = infer_signature(features, model.predict_proba(features))

    mlflow.set_tracking_uri(settings.tracking_uri)
    mlflow.set_experiment(settings.experiment)
    with mlflow.start_run() as run:
        # os eventos seguintes, inclusive os do MLflow, saem com o identificador
        # da execução, ao lado do run_id do comando
        structlog.contextvars.bind_contextvars(mlflow_run_id=run.info.run_id)
        mlflow.log_params(
            {"seed": experiment.seed}
            | {f"model.{name}": value for name, value in experiment.model}
        )
        mlflow.log_metrics(metrics)
        mlflow.set_tags(
            {"data_md5": file_md5(data_path), "model_md5": file_md5(model_path)}
        )
        mlflow.log_artifact(str(experiment_path))
        mlflow.sklearn.log_model(
            model,
            name="model",
            signature=signature,
            input_example=features.head(_EXAMPLE_ROWS),
            pyfunc_predict_fn="predict_proba",
            skops_trusted_types=_TRUSTED_TYPES,
        )
    _logger.info("evaluation_logged", experiment=settings.experiment)
    return str(run.info.run_id)
