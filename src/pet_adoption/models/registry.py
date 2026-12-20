"""Rastreamento das avaliações, registro e promoção do modelo no MLflow."""

__all__ = [
    "REFERENCE_FILE",
    "PROMOTED",
    "file_md5",
    "experiment_params",
    "log_evaluation",
    "challenger_wins",
    "Promotion",
    "promote",
]

import hashlib
import tempfile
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
from mlflow.models import Model, infer_signature
from mlflow.types import Schema
from sklearn.pipeline import Pipeline

from pet_adoption import __version__
from pet_adoption.config import (
    ExperimentSettings,
    MlflowSettings,
    SelectionSettings,
    load_experiment,
)
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.models.evaluate import evaluate_folds
from pet_adoption.models.persist import MODEL_SHA256_TAG, TRUSTED_TYPES, file_sha256
from pet_adoption.serving.inference import download_model_file

_logger = structlog.get_logger(__name__)

# quantos anúncios do teste vão com o modelo, como exemplo de entrada
_EXAMPLE_ROWS = 3

# a tag da versão do registro com a versão do pacote que gravou o modelo: a
# leitura depende do código dos transformadores do pacote
_PACKAGE_VERSION_TAG = "package_version"

# o artefato da execução com a referência do monitoramento: os anúncios de
# treino, com a probabilidade que o modelo prevê para cada um
REFERENCE_FILE = "reference.csv"

# o trecho da saída do comando `promote` quando ele troca o `@champion`: o fluxo
# de treino o procura, para medir a promoção
PROMOTED = "promovida a @champion"

# os aliases do ciclo de vida: o candidato, registrado a cada avaliação, e o
# modelo em produção, que só muda pela promoção
_CHALLENGER = "challenger"
_CHAMPION = "champion"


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
    reference: pd.DataFrame | None = None,
) -> str:
    """Registra uma avaliação do modelo como uma execução no MLflow.

    A execução guarda o experimento do treino (os parâmetros e o arquivo), as
    métricas, o modelo, com a assinatura e um exemplo do anúncio bruto, e o
    hash dos dados brutos e o do modelo, que a ligam às versões do DVC. O
    modelo entra no registro como uma versão nova, com o alias `@challenger`
    e as tags do SHA-256 do arquivo guardado no servidor, conferido na
    leitura, e da versão do pacote. Com a referência, ela vai para a execução,
    como o artefato que o monitoramento compara com as predições.

    Args:
        settings: o endereço do servidor, o experimento e o modelo do MLflow.
        model: o pipeline treinado.
        metrics: as métricas do conjunto de teste.
        test_data: os anúncios de teste.
        model_path: caminho do modelo gravado pelo treino, com o experimento
            ao lado, na extensão `.yaml`.
        data_path: caminho dos dados brutos que deram origem ao treino.
        reference: os anúncios de treino, com a probabilidade prevista.

    Returns:
        O identificador da execução no MLflow.
    """
    experiment_path = model_path.with_suffix(".yaml")
    experiment = load_experiment(experiment_path)
    listings = test_data[INPUT_COLUMNS]
    # a assinatura descreve o anúncio bruto, o contrato de entrada; ela vem do
    # teste inteiro, para incluir os campos que podem faltar
    with warnings.catch_warnings():
        # a única coluna inteira, a quantidade, é obrigatória no anúncio: o aviso
        # do MLflow sobre inteiros com valores ausentes não se aplica
        warnings.filterwarnings("ignore", message="Hint: Inferred schema contains int")
        signature = infer_signature(listings, model.predict_proba(listings))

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
        if reference is not None:
            with tempfile.TemporaryDirectory() as folder:
                reference_path = Path(folder) / REFERENCE_FILE
                reference.to_csv(reference_path, index=False)
                mlflow.log_artifact(str(reference_path))
        model_info = mlflow.sklearn.log_model(
            model,
            name="model",
            signature=signature,
            input_example=listings.head(_EXAMPLE_ROWS),
            pyfunc_predict_fn="predict_proba",
            skops_trusted_types=TRUSTED_TYPES,
            registered_model_name=settings.model_name,
        )
    version = str(model_info.registered_model_version)
    client = MlflowClient(settings.tracking_uri)
    # o hash é o do arquivo como o servidor o guardou, e não o do arquivo do
    # treino: o MLflow grava o modelo de novo, e o skops não repete os bytes
    with tempfile.TemporaryDirectory() as folder:
        stored = download_model_file(
            settings.tracking_uri, settings.model_name, version, Path(folder)
        )
        client.set_model_version_tag(
            settings.model_name, version, MODEL_SHA256_TAG, file_sha256(stored)
        )
    client.set_model_version_tag(
        settings.model_name, version, _PACKAGE_VERSION_TAG, __version__
    )
    client.set_registered_model_alias(settings.model_name, _CHALLENGER, version)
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
    # se o candidato recebe outra entrada: a promoção dispensa a regra
    contract_changed: bool = False
    # se o candidato é o mesmo experimento do campeão, treinado de novo com os
    # dados mais recentes: a promoção também dispensa a regra
    retrained: bool = False


def promote(
    settings: MlflowSettings,
    selection: SelectionSettings,
    train_data: pd.DataFrame,
) -> Promotion:
    """Compara o candidato com o campeão e, se ele vencer, o promove.

    Os 2 modelos são avaliados nos mesmos dados, pela validação cruzada dos
    experimentos que os treinaram, e não pelas métricas gravadas em épocas
    diferentes. Sem campeão, o candidato é promovido. Se o candidato recebe
    outra entrada (a assinatura muda), o campeão não serve a quem já envia a
    entrada nova: o candidato é promovido sem a regra, porque os testes do
    modelo, que rodam antes, já o aprovaram. Se o candidato é o mesmo
    experimento do campeão, a regra daria empate, e o campeão nunca seria
    trocado: o candidato, a mesma receita treinada com os dados mais recentes,
    é promovido sem a regra, também depois dos testes do modelo. A decisão fica
    gravada como uma tag da versão do candidato: `promoted`, `rejected`,
    `contract` ou `retrained`.

    Args:
        settings: o endereço do servidor e o nome do modelo no registro.
        selection: a regra de seleção.
        train_data: anúncios de treino, com os campos do contrato de entrada e
            o alvo.

    Returns:
        As versões comparadas e a decisão.
    """
    client = MlflowClient(settings.tracking_uri)
    challenger = client.get_model_version_by_alias(settings.model_name, _CHALLENGER)
    try:
        champion = client.get_model_version_by_alias(settings.model_name, _CHAMPION)
    except MlflowException:
        champion = None

    contract_changed = retrained = False
    if champion is None:
        promoted = True
    elif champion.version == challenger.version:
        return Promotion(str(challenger.version), str(champion.version), False)
    elif _inputs_of(challenger, settings) != _inputs_of(champion, settings):
        promoted = contract_changed = True
        _logger.info(
            "input_contract_changed",
            challenger=challenger.version,
            champion=champion.version,
        )
    else:
        challenger_experiment = _experiment_of(challenger, settings.tracking_uri)
        champion_experiment = _experiment_of(champion, settings.tracking_uri)
        if challenger_experiment.model_dump() == champion_experiment.model_dump():
            promoted = retrained = True
            _logger.info(
                "same_experiment_retrained",
                challenger=challenger.version,
                champion=champion.version,
            )
        else:
            challenger_scores = list(
                evaluate_folds(challenger_experiment, train_data, selection)
            )
            champion_scores = list(
                evaluate_folds(champion_experiment, train_data, selection)
            )
            promoted = challenger_wins(
                challenger_scores, champion_scores, selection.metric
            )
            _logger.info(
                "models_compared",
                metric=selection.metric,
                challenger=_summary(challenger_scores, selection.metric),
                champion=_summary(champion_scores, selection.metric),
            )

    decision = (
        "contract"
        if contract_changed
        else "retrained"
        if retrained
        else "promoted"
        if promoted
        else "rejected"
    )
    client.set_model_version_tag(
        settings.model_name, challenger.version, "promotion", decision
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
        str(challenger.version),
        str(champion.version) if champion else None,
        promoted,
        contract_changed,
        retrained,
    )


def _inputs_of(version: ModelVersion, settings: MlflowSettings) -> Schema | None:
    """Lê a entrada da assinatura da versão, gravada no arquivo `MLmodel` dela."""
    location = MlflowClient(settings.tracking_uri).get_model_version_download_uri(
        settings.model_name, version.version
    )
    path = mlflow.artifacts.download_artifacts(
        artifact_uri=f"{location}/MLmodel", tracking_uri=settings.tracking_uri
    )
    signature = Model.load(path).signature
    return signature.inputs if signature else None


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
