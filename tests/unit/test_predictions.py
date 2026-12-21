"""Testes do registro das predições, com o SQLite no lugar do Postgres."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import VALID_LISTING
from pydantic import SecretStr

from pet_adoption import __version__
from pet_adoption.config import PredictionsSettings
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.monitoring.predictions import PredictionLog, create_prediction_log

LISTING = {column: VALID_LISTING[column] for column in INPUT_COLUMNS}


@pytest.fixture
def prediction_log(tmp_path: Path) -> PredictionLog:
    """O registro num banco SQLite novo, com a tabela criada."""
    settings = PredictionsSettings(
        database_url=SecretStr(f"sqlite:///{tmp_path / 'predictions.db'}"), timeout=2
    )
    prediction_log = create_prediction_log(settings)
    assert prediction_log is not None
    prediction_log.create_table()
    return prediction_log


def window() -> tuple[datetime, datetime]:
    """Uma janela de um minuto em volta de agora."""
    now = datetime.now(UTC)
    return now - timedelta(seconds=30), now + timedelta(seconds=30)


def test_without_the_database_there_is_no_log() -> None:
    settings = PredictionsSettings(database_url=None, timeout=2)

    assert create_prediction_log(settings) is None


def test_the_log_is_created_without_connecting_to_the_database() -> None:
    url = "postgresql+psycopg://usuario:senha@host-que-nao-existe:5432/predictions"
    settings = PredictionsSettings(database_url=SecretStr(url), timeout=2)

    assert isinstance(create_prediction_log(settings), PredictionLog)


def test_predictions_are_recorded_and_read_in_order(
    prediction_log: PredictionLog,
) -> None:
    listings = pd.DataFrame([LISTING | {"porte": "Pequeno"}, LISTING])

    prediction_log.record(
        ["P1", "P2"], listings, np.array([0.8, 0.3]), [True, False], "4"
    )

    recorded = prediction_log.read(*window())
    assert recorded["id_pet"].tolist() == ["P1", "P2"]
    assert recorded["porte"].tolist() == ["Pequeno", "Medio"]
    assert recorded["probabilidade"].tolist() == [0.8, 0.3]
    assert recorded["previsao"].tolist() == [True, False]
    assert set(recorded["versao_modelo"]) == {"4"}
    assert set(recorded["versao_pacote"]) == {__version__}


def test_missing_fields_are_recorded_as_null(prediction_log: PredictionLog) -> None:
    listings = pd.DataFrame([LISTING | {"vacinado": None, "taxa_adocao": np.nan}])

    prediction_log.record(["P1"], listings, np.array([0.5]), [True], "1")

    (row,) = prediction_log.read(*window()).itertuples()
    assert row.vacinado is None
    assert pd.isna(row.taxa_adocao)


def test_predictions_outside_the_window_are_not_read(
    prediction_log: PredictionLog,
) -> None:
    prediction_log.record(["P1"], pd.DataFrame([LISTING]), np.array([0.5]), [True], "1")
    start, _ = window()

    assert prediction_log.read(start - timedelta(days=7), start).empty


def test_the_table_is_created_only_once(prediction_log: PredictionLog) -> None:
    prediction_log.record(["P1"], pd.DataFrame([LISTING]), np.array([0.5]), [True], "1")

    prediction_log.create_table()

    assert len(prediction_log.read(*window())) == 1
