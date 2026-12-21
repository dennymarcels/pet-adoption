"""Testes do drift e da performance realizada, com os lotes do gerador."""

from typing import Any

import numpy as np
import pandas as pd
import pytest
from generate_batch import generate

from pet_adoption.config import MonitoringSettings
from pet_adoption.data.clean import add_target
from pet_adoption.monitoring.report import OVERALL, check, join_labels

# a ROC AUC do teste do modelo que fez as predições
EXPECTED_ROC_AUC = 0.76


def batch(seed: int, n: int = 600, **drift: Any) -> pd.DataFrame:
    """Um lote do gerador, sem os erros de cadastro, com o alvo e a probabilidade.

    A probabilidade acompanha o alvo, com ruído: a ROC AUC fica perto da
    esperada; e a média dela é a taxa do lote, como num modelo calibrado.
    """
    listings = add_target(generate(n, seed=seed, dirt_multiplier=0, **drift))
    noise = np.random.default_rng(seed).uniform(size=n)
    probability = 0.35 * listings["alvo"] + 0.65 * noise
    calibrated = probability - probability.mean() + listings["alvo"].mean()
    return listings.assign(probabilidade=calibrated.clip(0, 1))


def rules(**changes: Any) -> MonitoringSettings:
    """As regras do arquivo, sem os segmentos e com os mínimos dos lotes pequenos."""
    values: dict[str, Any] = {"min_listings": 300, "min_labeled": 300, "segments": []}
    return MonitoringSettings(**values | changes)


@pytest.fixture(scope="module")
def reference() -> pd.DataFrame:
    """Os dados de treino do modelo, com a probabilidade prevista."""
    return batch(seed=1, n=2000)


def test_a_window_like_the_reference_does_not_ask_for_retraining(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2)

    monitoring = check(reference, current, current, rules(), EXPECTED_ROC_AUC)

    (overall,) = monitoring.checks
    assert overall.scope == OVERALL
    assert (overall.listings, overall.labeled) == (600, 600)
    assert overall.drift_share is not None
    assert overall.drift_share < 0.3
    assert overall.roc_auc is not None
    assert not monitoring.retrain
    assert monitoring.drift_report is not None
    assert monitoring.performance_report is not None


def test_drift_in_several_columns_asks_for_retraining(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2, age_shift=12, health_missing_multiplier=3)

    monitoring = check(reference, current, current.iloc[:0], rules(), 0.76)

    (overall,) = monitoring.checks
    assert {"idade_meses", "vacinado", "castrado"} <= set(overall.drifted_columns)
    assert monitoring.retrain
    (reason,) = monitoring.reasons
    assert reason.startswith(f"{OVERALL}: {len(overall.drifted_columns)} colunas")


def test_the_missing_fields_are_compared_as_a_category(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2).assign(vacinado=None)

    monitoring = check(reference, current, current.iloc[:0], rules(), 0.76)

    assert "vacinado" in monitoring.checks[0].drifted_columns


def test_below_the_minimum_the_drift_is_not_measured(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2, n=100, age_shift=24, health_missing_multiplier=3)

    monitoring = check(reference, current, current, rules(), EXPECTED_ROC_AUC)

    (overall,) = monitoring.checks
    assert overall.listings == 100
    assert (overall.drift_share, overall.roc_auc) == (None, None)
    assert not monitoring.retrain
    assert monitoring.drift_report is None


def test_a_realized_roc_auc_below_the_expected_asks_for_retraining(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2)
    # as probabilidades, embaralhadas, não acompanham mais o alvo
    shuffled = np.random.default_rng(3).permutation(current["probabilidade"])
    labeled = current.assign(probabilidade=shuffled)

    monitoring = check(reference, current, labeled, rules(), EXPECTED_ROC_AUC)

    overall = monitoring.checks[0]
    assert overall.roc_auc is not None
    assert overall.roc_auc < 0.6
    assert monitoring.reasons == [
        f"{OVERALL}: ROC AUC realizada de {overall.roc_auc:.3f}, abaixo de 0.710"
    ]


def test_a_realized_rate_away_from_the_predicted_asks_for_retraining(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2)
    # o modelo prevê mais adoções do que acontecem, na mesma ordem
    labeled = current.assign(probabilidade=current["probabilidade"] + 0.1)

    monitoring = check(reference, current, labeled, rules(), EXPECTED_ROC_AUC)

    overall = monitoring.checks[0]
    assert overall.observed_rate is not None
    assert overall.predicted_rate is not None
    assert overall.predicted_rate - overall.observed_rate == pytest.approx(
        0.1, abs=0.02
    )
    assert overall.roc_auc is not None
    assert overall.roc_auc > EXPECTED_ROC_AUC - 0.05
    assert monitoring.reasons == [
        f"{OVERALL}: taxa de adoção realizada de {overall.observed_rate:.1%}, "
        f"contra {overall.predicted_rate:.1%} prevista (diferença acima de 5%)"
    ]


def test_labels_of_a_single_class_do_not_measure_the_roc_auc(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2)
    labeled = current[current["alvo"] == 1]

    monitoring = check(
        reference, current, labeled, rules(min_labeled=10), EXPECTED_ROC_AUC
    )

    assert monitoring.checks[0].roc_auc is None
    assert monitoring.performance_report is None


def test_segments_measure_the_roc_auc_but_only_the_drift_decides(
    reference: pd.DataFrame,
) -> None:
    current = batch(seed=2, n=1500)
    # no porte grande, as probabilidades não acompanham o alvo
    large = current["porte"] == "Grande"
    labeled = current.copy()
    labeled.loc[large, "probabilidade"] = np.linspace(0, 1, large.sum())

    monitoring = check(
        reference,
        current,
        labeled,
        rules(segments=["porte"], min_listings=200, min_labeled=200),
        0.6,
    )

    scopes = {scope_check.scope: scope_check for scope_check in monitoring.checks}
    assert list(scopes) == [OVERALL, "porte=Pequeno", "porte=Medio", "porte=Grande"]
    large_check = scopes["porte=Grande"]
    assert large_check.roc_auc is not None
    assert large_check.roc_auc < 0.55
    assert large_check.drift_share is not None
    assert not monitoring.retrain


def test_drift_in_a_segment_asks_for_retraining(reference: pd.DataFrame) -> None:
    current = batch(seed=2, n=1500)
    # só os anúncios de porte grande ficam sem os campos de saúde
    large = current["porte"] == "Grande"
    current.loc[large, ["vacinado", "vermifugado", "castrado"]] = None
    current.loc[large, "idade_meses"] += 36

    monitoring = check(
        reference,
        current,
        current.iloc[:0],
        rules(segments=["porte"], min_listings=200),
        EXPECTED_ROC_AUC,
    )

    scopes = {reason.split(":")[0] for reason in monitoring.reasons}
    assert "porte=Grande" in scopes
    assert not {"porte=Pequeno", "porte=Medio"} & scopes


def test_labels_join_the_first_prediction_of_each_listing() -> None:
    predictions = pd.DataFrame(
        {"id_pet": ["P1", "P2", "P1", "P3"], "probabilidade": [0.1, 0.2, 0.9, 0.4]}
    )
    labels = pd.DataFrame(
        {
            "id_pet": ["P1", "P2", "P4", "P3"],
            "adotado_rapido": ["Sim", "Nao", "Sim", None],
        }
    )

    labeled = join_labels(predictions, labels)

    assert labeled["id_pet"].tolist() == ["P1", "P2"]
    assert labeled["probabilidade"].tolist() == [0.1, 0.2]
    assert labeled["alvo"].tolist() == [1, 0]
