"""Rastreamento das avaliações, registro e promoção do modelo no MLflow."""

__all__ = [
    "file_md5",
    "experiment_params",
    "log_evaluation",
    "challenger_wins",
    "Promotion",
    "promote",
]

import hashlib
import warnings
from pathlib import Path
from typing import Any, NamedTuple

import mlflow
import numpy as np
import pandas as pd
import structlog
from mlflow import MlflowClient
from mlflow.entities.model_registry import ModelVersion
from mlflow.exceptions import MlflowException
from mlflow.models import infer_signature
from sklearn.pipeline import Pipeline

from pet_adoption.config import (
    ExperimentSettings,
    MlflowSettings,
    SelectionSettings,
    load_experiment,
)
from pet_adoption.features.columns import FEATURES
from pet_adoption.models.evaluate import evaluate_folds

_logger = structlog.get_logger(__name__)

# quantos anúncios do teste vão com o modelo, como exemplo de entrada
_EXAMPLE_ROWS = 3

# os aliases do ciclo de vida: o candidato, registrado a cada avaliação, e o
# modelo em produção, que só muda pela promoção
_CHALLENGER = "challenger"
_CHAMPION = "champion"

# o skops, o formato do MLflow para o scikit-learn, só lê os tipos que conhece;
# o projeto confia nos que os seus modelos guardam, porque ele mesmo os treina:
# os tipos de dados do NumPy, as árvores do random forest e do Extra Trees, as
# do Gradient Boosting por histograma, a busca dos vizinhos do KNN, que monta
# uma árvore com a distância euclidiana quando há poucos atributos, e a
# calibração do SVM
_TRUSTED_TYPES = [
    "numpy.dtype",
    "sklearn.tree._tree.Tree",
    "sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor",
    "sklearn.neighbors._kd_tree.KDTree",
    "sklearn.metrics._dist_metrics.EuclideanDistance64",
    "sklearn.calibration._CalibratedClassifier",
    "sklearn.calibration._SigmoidCalibration",
]


def file_md5(path: Path) -> str:
    """Calcula o MD5 do conteúdo de um arquivo, como o DVC no `.dvc` e no `dvc.lock`.

    Args:
        path: caminho do arquivo.

    Returns:
        O hash, em hexadecimal.
    """
    with path.open("rb") as file:
        return hashlib.file_digest(file, "md5").hexdigest()


def experiment_params(experiment: ExperimentSettings) -> dict[str, Any]:
    """Os parâmetros de um experimento, num nível só, como o MLflow os guarda.

    Args:
        experiment: o modelo, com os hiperparâmetros, e a semente.

    Returns:
        A semente e os campos do modelo, com o prefixo `model.`.
    """
    return {"seed": experiment.seed} | {
        f"model.{name}": value for name, value in experiment.model
    }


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
    dados brutos e o do modelo, que a ligam às versões do DVC. O modelo entra
    no registro como uma versão nova, com o alias `@challenger`.

    Args:
        settings: o endereço do servidor, o experimento e o modelo do MLflow.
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
        mlflow.log_params(experiment_params(experiment))
        mlflow.log_metrics(metrics)
        mlflow.set_tags(
            {"data_md5": file_md5(data_path), "model_md5": file_md5(model_path)}
        )
        mlflow.log_artifact(str(experiment_path))
        model_info = mlflow.sklearn.log_model(
            model,
            name="model",
            signature=signature,
            input_example=features.head(_EXAMPLE_ROWS),
            pyfunc_predict_fn="predict_proba",
            skops_trusted_types=_TRUSTED_TYPES,
            registered_model_name=settings.model_name,
        )
    version = str(model_info.registered_model_version)
    MlflowClient(settings.tracking_uri).set_registered_model_alias(
        settings.model_name, _CHALLENGER, version
    )
    _logger.info(
        "evaluation_logged",
        experiment=settings.experiment,
        model=settings.model_name,
        version=version,
    )
    return str(run.info.run_id)


def challenger_wins(
    challenger: list[dict[str, float]],
    champion: list[dict[str, float]],
    metric: str,
) -> bool:
    """Aplica a regra de seleção às métricas das dobras dos 2 modelos.

    O candidato vence se a média da métrica superar a do campeão por mais de
    um desvio padrão (o maior dos 2) ou, dentro dele, se o *Brier score* médio
    for menor. No empate, o campeão fica: trocar de modelo sem ganho tem custo.

    Args:
        challenger: as métricas de cada dobra, do candidato.
        champion: as métricas de cada dobra, do campeão.
        metric: a métrica da regra, como `roc_auc`.

    Returns:
        Se o candidato vence.
    """
    challenger_metric = np.array([fold[metric] for fold in challenger])
    champion_metric = np.array([fold[metric] for fold in champion])
    difference = challenger_metric.mean() - champion_metric.mean()
    deviation = max(challenger_metric.std(), champion_metric.std())
    if abs(difference) > deviation:
        return bool(difference > 0)
    challenger_brier = np.mean([fold["brier"] for fold in challenger])
    champion_brier = np.mean([fold["brier"] for fold in champion])
    return bool(challenger_brier < champion_brier)


class Promotion(NamedTuple):
    """O resultado de uma promoção: as versões comparadas e a decisão."""

    challenger: str
    # a versão que era o campeão antes da promoção; None se não havia
    champion: str | None
    promoted: bool


def promote(
    settings: MlflowSettings,
    selection: SelectionSettings,
    train_data: pd.DataFrame,
) -> Promotion:
    """Compara o candidato com o campeão e, se ele vencer, o promove.

    Os 2 modelos são avaliados nos mesmos dados, pela validação cruzada dos
    experimentos que os treinaram, e não pelas métricas gravadas em épocas
    diferentes. Sem campeão, o candidato é promovido. A decisão fica gravada
    como uma tag da versão do candidato.

    Args:
        settings: o endereço do servidor e o nome do modelo no registro.
        selection: a regra de seleção.
        train_data: dados de treino, tratados, com os atributos e o alvo.

    Returns:
        As versões comparadas e a decisão.
    """
    client = MlflowClient(settings.tracking_uri)
    challenger = client.get_model_version_by_alias(settings.model_name, _CHALLENGER)
    try:
        champion = client.get_model_version_by_alias(settings.model_name, _CHAMPION)
    except MlflowException:
        champion = None

    if champion is None:
        promoted = True
    elif champion.version == challenger.version:
        return Promotion(str(challenger.version), str(champion.version), False)
    else:
        challenger_scores = list(
            evaluate_folds(
                _experiment_of(challenger, settings.tracking_uri), train_data, selection
            )
        )
        champion_scores = list(
            evaluate_folds(
                _experiment_of(champion, settings.tracking_uri), train_data, selection
            )
        )
        promoted = challenger_wins(challenger_scores, champion_scores, selection.metric)
        _logger.info(
            "models_compared",
            metric=selection.metric,
            challenger=_summary(challenger_scores, selection.metric),
            champion=_summary(champion_scores, selection.metric),
        )

    client.set_model_version_tag(
        settings.model_name,
        challenger.version,
        "promotion",
        "promoted" if promoted else "rejected",
    )
    if promoted:
        client.set_registered_model_alias(
            settings.model_name, _CHAMPION, challenger.version
        )
    _logger.info(
        "promotion_decided",
        model=settings.model_name,
        version=challenger.version,
        promoted=promoted,
    )
    return Promotion(
        str(challenger.version), str(champion.version) if champion else None, promoted
    )


def _experiment_of(version: ModelVersion, tracking_uri: str) -> ExperimentSettings:
    """Lê o experimento que treinou a versão, gravado na execução dela."""
    path = mlflow.artifacts.download_artifacts(
        run_id=version.run_id, artifact_path="model.yaml", tracking_uri=tracking_uri
    )
    return load_experiment(Path(path))


def _summary(scores: list[dict[str, float]], metric: str) -> dict[str, float]:
    """Resume as dobras: a média e o desvio padrão da métrica e o *Brier* médio."""
    values = [fold[metric] for fold in scores]
    return {
        "mean": round(float(np.mean(values)), 3),
        "std": round(float(np.std(values)), 3),
        "brier": round(float(np.mean([fold["brier"] for fold in scores])), 3),
    }
