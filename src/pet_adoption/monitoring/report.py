"""O drift e a performance realizada do modelo em produção, com o Evidently.

O monitoramento compara as predições registradas pela API com a referência, os
dados de treino do modelo que as fez: o drift das colunas do anúncio e o da
probabilidade prevista, pelas distâncias da configuração. Quando os rótulos
chegam, 30 dias depois da publicação, as predições são juntadas a eles pelo
`id_pet`: a ROC AUC realizada é comparada com a do teste do modelo, e a taxa
de adoção realizada, com a probabilidade média prevista (a calibração). A ROC
AUC só mede a ordem dos anúncios: um drift de conceito que muda a proporção
das adoções rápidas, e não a ordem, só aparece na calibração. O drift decide
no geral e em cada segmento; a performance só decide no geral: dentro de um
segmento, o atributo que o define não separa mais os anúncios, e a ROC AUC cai
sem nada de errado; e a taxa de cada segmento, com o mínimo de rótulos, varia
o bastante para que os segmentos juntos deem alarmes falsos. Nos segmentos, a
performance é medida, para o diagnóstico. Tudo sempre com um mínimo de
anúncios: abaixo dele, as medidas são registradas, e nada é decidido.
"""

__all__ = [
    "NUMERICAL_COLUMNS",
    "CATEGORICAL_COLUMNS",
    "PREDICTION",
    "OVERALL",
    "MISSING_CATEGORY",
    "ScopeCheck",
    "Monitoring",
    "join_labels",
    "check",
]

from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from evidently import BinaryClassification, DataDefinition, Dataset, Report
from evidently.core.report import Snapshot
from evidently.metrics import DriftedColumnsCount, MeanValue, RocAuc, ValueDrift
from evidently.tests import gte, lt

from pet_adoption.config import MonitoringSettings
from pet_adoption.data.clean import add_target
from pet_adoption.data.domain import SEXES, SIZES, SPECIES
from pet_adoption.features.columns import TARGET

# as colunas do anúncio comparadas com a referência; o nome e a descrição,
# textos livres, ficam de fora
NUMERICAL_COLUMNS = ["idade_meses", "taxa_adocao", "quantidade"]
CATEGORICAL_COLUMNS = [
    "tipo",
    "raca",
    "cor",
    "porte",
    "sexo",
    "vacinado",
    "vermifugado",
    "castrado",
]
# a probabilidade prevista, comparada como uma coluna numérica a mais
PREDICTION = "probabilidade"
# o nome do escopo de todos os anúncios, ao lado dos segmentos
OVERALL = "geral"
# a categoria dos campos não informados, comparada como as outras
MISSING_CATEGORY = "(ausente)"

_SEGMENT_VALUES = {"porte": SIZES, "tipo": SPECIES, "sexo": SEXES}

# o tipo das métricas nos testes do relatório
_VALUE_DRIFT = "evidently:metric_v2:ValueDrift"
_DRIFTED_COLUMNS = "evidently:metric_v2:DriftedColumnsCount"
_ROC_AUC = "evidently:metric_v2:RocAuc"
_MEAN_VALUE = "evidently:metric_v2:MeanValue"


@dataclass(frozen=True)
class ScopeCheck:
    """As medidas de um escopo: o geral ou um segmento, como `porte=Grande`.

    Attributes:
        scope: o escopo.
        listings: as predições da janela, comparadas com a referência.
        labeled: as predições com o rótulo.
        drift_share: a proporção das colunas com drift; `None` abaixo do mínimo.
        drifted_columns: as colunas com drift.
        roc_auc: a ROC AUC realizada; `None` abaixo do mínimo ou sem as 2 classes.
        observed_rate: a taxa de adoção realizada, a proporção do alvo; `None`
            como a ROC AUC.
        predicted_rate: a probabilidade média prevista, para as mesmas predições.
        reasons: o que pede o retreino; vazio se nada pede.
    """

    scope: str
    listings: int
    labeled: int
    drift_share: float | None = None
    drifted_columns: list[str] = field(default_factory=list)
    roc_auc: float | None = None
    observed_rate: float | None = None
    predicted_rate: float | None = None
    reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Monitoring:
    """O resultado do monitoramento de uma janela.

    Attributes:
        checks: as medidas do geral e de cada segmento, nessa ordem.
        drift_report: o relatório do drift no geral, ou `None` abaixo do mínimo.
        performance_report: o da performance no geral, ou `None` sem os rótulos.
    """

    checks: list[ScopeCheck]
    drift_report: Snapshot | None = None
    performance_report: Snapshot | None = None

    @property
    def reasons(self) -> list[str]:
        """O que pede o retreino, em todos os escopos."""
        return [reason for check in self.checks for reason in check.reasons]

    @property
    def retrain(self) -> bool:
        """Se a evidência pede o retreino."""
        return bool(self.reasons)


def join_labels(predictions: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """Junta as predições aos rótulos que chegaram, pelo `id_pet`.

    Um anúncio previsto mais de uma vez fica com a primeira predição, a da
    publicação. Os anúncios sem predição (de antes do registro, ou recusados
    pelo contrato da API) e as predições sem rótulo ficam de fora.

    Args:
        predictions: as predições registradas, na ordem em que foram gravadas.
        labels: os anúncios com o `id_pet` e a coluna `adotado_rapido`.

    Returns:
        As predições com o rótulo, na coluna `alvo`.
    """
    first = predictions.drop_duplicates("id_pet", keep="first")
    targets = add_target(labels[["id_pet", "adotado_rapido"]].dropna())
    return first.merge(
        targets[["id_pet", TARGET]].drop_duplicates("id_pet"), on="id_pet"
    )


def _definition(labeled: bool) -> DataDefinition:
    """As colunas que o Evidently compara, com a classificação binária.

    Com os rótulos, o alvo também é numérico: a média dele é a taxa realizada.
    """
    target = [TARGET] if labeled else []
    return DataDefinition(
        numerical_columns=[*NUMERICAL_COLUMNS, PREDICTION, *target],
        categorical_columns=CATEGORICAL_COLUMNS,
        classification=[
            BinaryClassification(target=TARGET, prediction_probas=PREDICTION)
        ],
    )


def _dataset(data: pd.DataFrame) -> Dataset:
    """As colunas do monitoramento de uma tabela, como um conjunto do Evidently.

    Nas categóricas, o campo ausente vira uma categoria: o Evidently ignora os
    ausentes, e a proporção dos campos não informados é parte do drift.
    """
    columns = [*NUMERICAL_COLUMNS, PREDICTION, *CATEGORICAL_COLUMNS]
    labeled = TARGET in data.columns
    if labeled:
        columns.append(TARGET)
    frame = data[columns].copy()
    frame[CATEGORICAL_COLUMNS] = (
        frame[CATEGORICAL_COLUMNS].astype(object).fillna(MISSING_CATEGORY)
    )
    return Dataset.from_pandas(frame, data_definition=_definition(labeled))


def _failed(snapshot: Snapshot, metric_type: str) -> list[dict[str, Any]]:
    """Os parâmetros das métricas de um tipo cujos testes falharam."""
    tests: list[dict[str, Any]] = snapshot.dict()["tests"]
    return [
        test["metric_config"]["params"]
        for test in tests
        if test["metric_config"]["params"]["type"] == metric_type
        and test["status"] == "FAIL"
    ]


def _metric(snapshot: Snapshot, metric_type: str) -> Any:
    """O valor da métrica de um tipo no relatório."""
    metrics: list[dict[str, Any]] = snapshot.dict()["metrics"]
    (value,) = [
        metric["value"] for metric in metrics if metric["config"]["type"] == metric_type
    ]
    return value


def _mean(snapshot: Snapshot, column: str) -> float:
    """A média de uma coluna no relatório."""
    metrics: list[dict[str, Any]] = snapshot.dict()["metrics"]
    (value,) = [
        metric["value"]
        for metric in metrics
        if metric["config"]["type"] == _MEAN_VALUE
        and metric["config"]["column"] == column
    ]
    return float(value)


def _drift(
    reference: pd.DataFrame, current: pd.DataFrame, settings: MonitoringSettings
) -> Snapshot:
    """Compara as colunas da janela com as da referência, uma a uma."""
    numerical, categorical = settings.numerical, settings.categorical
    metrics: list[Any] = [
        ValueDrift(
            column=column, method=numerical.method, threshold=numerical.threshold
        )
        for column in [*NUMERICAL_COLUMNS, PREDICTION]
    ] + [
        ValueDrift(
            column=column, method=categorical.method, threshold=categorical.threshold
        )
        for column in CATEGORICAL_COLUMNS
    ]
    metrics.append(
        DriftedColumnsCount(
            columns=[*NUMERICAL_COLUMNS, PREDICTION, *CATEGORICAL_COLUMNS],
            num_method=numerical.method,
            num_threshold=numerical.threshold,
            cat_method=categorical.method,
            cat_threshold=categorical.threshold,
            drift_share=settings.drift_share,
            # o teste da proporção das colunas, e não o da contagem (tests)
            share_tests=[lt(settings.drift_share)],
        )
    )
    report = Report(metrics, include_tests=True)
    return report.run(_dataset(current), _dataset(reference))


def _performance(labeled: pd.DataFrame, minimum_roc_auc: float | None) -> Snapshot:
    """Mede a ROC AUC realizada, com o teste do mínimo, e a calibração.

    A calibração compara as médias do alvo e da probabilidade prevista: a
    diferença é testada no `check`, porque o Evidently testa cada métrica
    sozinha.
    """
    tests = [gte(minimum_roc_auc)] if minimum_roc_auc is not None else []
    report = Report(
        [RocAuc(tests=tests), MeanValue(column=TARGET), MeanValue(column=PREDICTION)],
        include_tests=True,
    )
    return report.run(_dataset(labeled), None)


def _scopes(
    data: pd.DataFrame, settings: MonitoringSettings
) -> list[tuple[str, pd.Series]]:
    """As linhas de cada escopo: o geral e cada valor de cada segmento."""
    scopes = [(OVERALL, pd.Series(True, index=data.index))]
    for column in settings.segments:
        for value in _SEGMENT_VALUES[column]:
            scopes.append((f"{column}={value}", data[column] == value))
    return scopes


def check(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    labeled: pd.DataFrame,
    settings: MonitoringSettings,
    expected_roc_auc: float,
) -> Monitoring:
    """Mede o drift e a performance realizada, no geral e em cada segmento.

    Args:
        reference: os dados de treino do modelo, com a probabilidade prevista.
        current: as predições da janela, do mesmo modelo.
        labeled: as predições com o rótulo, na coluna `alvo`, do mesmo modelo.
        settings: os métodos, os limiares, o mínimo e os segmentos.
        expected_roc_auc: a ROC AUC do teste do modelo, a que se espera.

    Returns:
        As medidas de cada escopo, o que pede o retreino e os relatórios do geral.
    """
    minimum_roc_auc = expected_roc_auc - settings.max_roc_auc_drop
    reference_rows = dict(_scopes(reference, settings))
    labeled_rows = dict(_scopes(labeled, settings))
    checks: list[ScopeCheck] = []
    reports: dict[str, Snapshot] = {}
    for scope, rows in _scopes(current, settings):
        window = current[rows]
        with_labels = labeled[labeled_rows[scope]]
        measures: dict[str, Any] = {}
        reasons: list[str] = []
        if len(window) >= settings.min_listings:
            drift = _drift(reference[reference_rows[scope]], window, settings)
            drifted = [params["column"] for params in _failed(drift, _VALUE_DRIFT)]
            share = _metric(drift, _DRIFTED_COLUMNS)["share"]
            measures |= {"drift_share": float(share), "drifted_columns": drifted}
            if _failed(drift, _DRIFTED_COLUMNS):
                reasons.append(
                    f"{scope}: {len(drifted)} colunas com drift ({share:.0%}), "
                    f"a partir de {settings.drift_share:.0%}"
                )
            if scope == OVERALL:
                reports["drift"] = drift
        if (
            len(with_labels) >= settings.min_labeled
            and with_labels[TARGET].nunique() == 2
        ):
            overall = scope == OVERALL
            performance = _performance(
                with_labels, minimum_roc_auc if overall else None
            )
            roc_auc = float(_metric(performance, _ROC_AUC))
            observed = _mean(performance, TARGET)
            predicted = _mean(performance, PREDICTION)
            measures |= {
                "roc_auc": roc_auc,
                "observed_rate": observed,
                "predicted_rate": predicted,
            }
            if _failed(performance, _ROC_AUC):
                reasons.append(
                    f"{scope}: ROC AUC realizada de {roc_auc:.3f}, abaixo de "
                    f"{minimum_roc_auc:.3f}"
                )
            if overall and abs(observed - predicted) > settings.max_calibration_gap:
                reasons.append(
                    f"{scope}: taxa de adoção realizada de {observed:.1%}, contra "
                    f"{predicted:.1%} prevista (diferença acima de "
                    f"{settings.max_calibration_gap:.0%})"
                )
            if overall:
                reports["performance"] = performance
        checks.append(
            ScopeCheck(
                scope, len(window), len(with_labels), **measures, reasons=reasons
            )
        )
    return Monitoring(checks, reports.get("drift"), reports.get("performance"))
