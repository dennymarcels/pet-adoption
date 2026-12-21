"""O monitoramento de uma janela, com o MLflow: a referência e o histórico.

O modelo em produção, o `@champion`, traz da execução que o avaliou a ROC AUC
do teste e a referência, os anúncios de treino com a probabilidade prevista.
Só as predições dele entram na comparação: as de outra versão foram feitas por
outro modelo, com outra referência. Cada monitoramento vira uma execução no
experimento do monitoramento, com as medidas de cada escopo, a decisão e os
relatórios do Evidently: o histórico do modelo ao longo do tempo.
"""

__all__ = [
    "Champion",
    "WindowResult",
    "load_champion",
    "monitor_window",
    "log_monitoring",
    "describe",
]

import json
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import mlflow
import pandas as pd
import structlog
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from pet_adoption.config import MlflowSettings, MonitoringSettings
from pet_adoption.models.registry import REFERENCE_FILE
from pet_adoption.monitoring.predictions import PredictionLog
from pet_adoption.monitoring.report import (
    OVERALL,
    Monitoring,
    ScopeCheck,
    check,
    join_labels,
)

_CHAMPION = "champion"

_logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Champion:
    """O modelo em produção, com o que o monitoramento compara.

    Attributes:
        version: a versão no registro.
        roc_auc: a ROC AUC no conjunto de teste, da avaliação.
        reference: os anúncios de treino, com a probabilidade prevista; `None`
            se a avaliação não gravou a referência.
    """

    version: str
    roc_auc: float
    reference: pd.DataFrame | None


@dataclass(frozen=True)
class WindowResult:
    """O monitoramento de uma janela, com as predições que ficaram de fora.

    Attributes:
        monitoring: as medidas e a decisão.
        other_versions: as predições da janela feitas por outra versão.
    """

    monitoring: Monitoring
    other_versions: int


def load_champion(settings: MlflowSettings) -> Champion:
    """Lê do registro o `@champion`, a ROC AUC do teste e a referência dele.

    Args:
        settings: o endereço do servidor e o nome do modelo.

    Returns:
        O modelo em produção.
    """
    client = MlflowClient(settings.tracking_uri)
    version = client.get_model_version_by_alias(settings.model_name, _CHAMPION)
    run = client.get_run(str(version.run_id))
    try:
        path = mlflow.artifacts.download_artifacts(
            run_id=version.run_id,
            artifact_path=REFERENCE_FILE,
            tracking_uri=settings.tracking_uri,
        )
        reference: pd.DataFrame | None = pd.read_csv(path)
    except (MlflowException, OSError):
        reference = None
    return Champion(str(version.version), run.data.metrics["roc_auc"], reference)


def monitor_window(
    prediction_log: PredictionLog,
    champion: Champion,
    rules: MonitoringSettings,
    window: tuple[datetime, datetime],
    labels: pd.DataFrame | None,
) -> WindowResult:
    """Compara as predições do `@champion` com a referência e com os rótulos.

    Sem a referência, como num modelo avaliado antes do monitoramento, nada é
    comparado, e o retreino é pedido: ele grava a referência.

    Args:
        prediction_log: o banco das predições.
        champion: o modelo em produção.
        rules: os métodos, os limiares, a janela e os segmentos.
        window: o começo e o fim da janela do drift.
        labels: os anúncios que chegaram com o rótulo; `None` sem eles.

    Returns:
        As medidas, a decisão e as predições de outras versões.
    """
    predictions = prediction_log.read(*window)
    current = predictions[predictions["versao_modelo"] == champion.version]
    labeled = pd.DataFrame(columns=[*current.columns, "alvo"])
    if labels is not None:
        found = prediction_log.find(labels["id_pet"].astype(str).tolist())
        labeled = join_labels(found[found["versao_modelo"] == champion.version], labels)
    if champion.reference is None:
        reason = (
            f"a versão {champion.version} não tem a referência ({REFERENCE_FILE}): "
            "o retreino a grava"
        )
        checks = [ScopeCheck(OVERALL, len(current), len(labeled), reasons=[reason])]
        return WindowResult(Monitoring(checks), len(predictions) - len(current))
    monitoring = check(
        champion.reference, current, labeled, rules, expected_roc_auc=champion.roc_auc
    )
    return WindowResult(monitoring, len(predictions) - len(current))


def _metric_name(name: str, scope: str) -> str:
    """O nome de uma medida de um escopo no MLflow: `drift_share.porte.Grande`."""
    return name if scope == OVERALL else f"{name}.{scope.replace('=', '.')}"


def log_monitoring(
    settings: MlflowSettings,
    result: WindowResult,
    champion: Champion,
    window: tuple[datetime, datetime],
    labels: str | None,
) -> str:
    """Registra o monitoramento de uma janela como uma execução no MLflow.

    As medidas de cada escopo viram métricas; a versão do modelo, a janela, o
    lote dos rótulos e a decisão, tags; e os relatórios do Evidently, em HTML,
    e o resumo, em JSON, artefatos.

    Args:
        settings: o endereço do servidor e o experimento do monitoramento.
        result: as medidas e a decisão.
        champion: o modelo que fez as predições.
        window: o começo e o fim da janela do drift.
        labels: o endereço do lote dos rótulos; `None` sem ele.

    Returns:
        O identificador da execução.
    """
    monitoring = result.monitoring
    metrics: dict[str, float] = {}
    for scope_check in monitoring.checks:
        scope = scope_check.scope
        metrics[_metric_name("listings", scope)] = scope_check.listings
        metrics[_metric_name("labeled", scope)] = scope_check.labeled
        if scope_check.drift_share is not None:
            metrics[_metric_name("drift_share", scope)] = scope_check.drift_share
        for name in ["roc_auc", "observed_rate", "predicted_rate"]:
            value = getattr(scope_check, name)
            if value is not None:
                metrics[_metric_name(name, scope)] = value
    mlflow.set_tracking_uri(settings.tracking_uri)
    mlflow.set_experiment(settings.monitoring_experiment)
    with mlflow.start_run() as run:
        structlog.contextvars.bind_contextvars(mlflow_run_id=run.info.run_id)
        mlflow.log_metrics(metrics)
        mlflow.set_tags(
            {
                "model_version": champion.version,
                "window_start": window[0].isoformat(),
                "window_end": window[1].isoformat(),
                "labels": labels or "",
                "retrain": str(monitoring.retrain).lower(),
            }
        )
        summary = {
            "retrain": monitoring.retrain,
            "reasons": monitoring.reasons,
            "other_versions": result.other_versions,
            "checks": [asdict(scope_check) for scope_check in monitoring.checks],
        }
        mlflow.log_text(
            json.dumps(summary, indent=2, ensure_ascii=False), "summary.json"
        )
        with tempfile.TemporaryDirectory() as folder:
            for name, report in [
                ("drift", monitoring.drift_report),
                ("performance", monitoring.performance_report),
            ]:
                if report is not None:
                    path = Path(folder) / f"{name}.html"
                    report.save_html(str(path))
                    mlflow.log_artifact(str(path))
    _logger.info(
        "monitoring_logged",
        experiment=settings.monitoring_experiment,
        version=champion.version,
        retrain=monitoring.retrain,
    )
    return str(run.info.run_id)


def describe(
    result: WindowResult,
    champion: Champion,
    window: tuple[datetime, datetime],
    rules: MonitoringSettings,
) -> list[str]:
    """Descreve o monitoramento para quem rodou o comando, uma linha por escopo."""
    start, end = (moment.strftime("%Y-%m-%d %H:%M") for moment in window)
    lines = [
        f"O modelo em produção: versão {champion.version}, ROC AUC de "
        f"{champion.roc_auc:.3f} no teste.",
        f"A janela: de {start} a {end} (UTC); predições de outras versões, fora "
        f"da comparação: {result.other_versions}.",
    ]
    for scope_check in result.monitoring.checks:
        parts = [
            f"{scope_check.listings} predições",
            f"{scope_check.labeled} com o rótulo",
        ]
        if scope_check.drift_share is None:
            # abaixo do mínimo, ou sem a referência, cujo motivo vem na decisão
            below = scope_check.listings < rules.min_listings
            minimum = f" (mínimo de {rules.min_listings})" if below else ""
            parts.append(f"drift não medido{minimum}")
        else:
            columns = ", ".join(scope_check.drifted_columns) or "nenhuma"
            parts.append(
                f"colunas com drift: {scope_check.drift_share:.0%} ({columns})"
            )
        if scope_check.roc_auc is not None:
            parts.append(f"ROC AUC realizada de {scope_check.roc_auc:.3f}")
        if scope_check.observed_rate is not None:
            parts.append(
                f"adoção realizada de {scope_check.observed_rate:.1%}, prevista "
                f"de {scope_check.predicted_rate:.1%}"
            )
        lines.append(f"{scope_check.scope}: " + "; ".join(parts) + ".")
    return lines
