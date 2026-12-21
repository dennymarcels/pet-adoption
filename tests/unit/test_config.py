"""Testes da configuração em camadas."""

import os
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import EXPERIMENTS
from pydantic import ValidationError

from pet_adoption.config import (
    ExperimentSettings,
    MonitoringSettings,
    SelectionSettings,
    Settings,
    TuningSettings,
    get_settings,
    load_experiment,
)

RANDOM_FOREST = """
seed: 42
model:
  name: random_forest
  n_estimators: 300
  min_samples_leaf: 5
  max_depth: null
"""


@pytest.fixture(autouse=True)
def env_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Isola a configuração da máquina: sem as variáveis do projeto e sem o `.env`.

    Devolve o caminho de um `.env` numa pasta temporária, que o teste pode criar.
    """
    for name in list(os.environ):
        if name.startswith("PET_ADOPTION_"):
            monkeypatch.delenv(name)
    path = tmp_path / ".env"
    monkeypatch.setitem(Settings.model_config, "env_file", path)
    return path


def test_yaml_values_are_read() -> None:
    assert get_settings().logging.level == "INFO"


def test_environment_variable_overrides_yaml(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PET_ADOPTION_LOGGING__LEVEL", "DEBUG")
    assert get_settings().logging.level == "DEBUG"


def test_mlflow_address_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PET_ADOPTION_MLFLOW__TRACKING_URI", "http://mlflow:5000")
    settings = get_settings()
    assert settings.mlflow.tracking_uri == "http://mlflow:5000"
    assert settings.mlflow.experiment == "pet-adoption"


def test_log_file_is_optional_and_relative_to_the_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert get_settings().logging.file is None

    get_settings.cache_clear()
    monkeypatch.setenv("PET_ADOPTION_LOGGING__FILE", "logs/api.log")
    root = Path(__file__).resolve().parents[2]
    assert get_settings().logging.file == root / "logs" / "api.log"


def test_incoming_zone_is_local_and_relative_to_the_root() -> None:
    incoming = Path(get_settings().paths.incoming)

    assert incoming.is_absolute()
    assert incoming.parts[-2:] == ("data", "incoming")


def test_incoming_zone_in_the_cloud_is_kept_as_an_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PET_ADOPTION_PATHS__INCOMING", "gs://bucket/incoming")

    assert get_settings().paths.incoming == "gs://bucket/incoming"


def test_dotenv_ignores_variables_without_the_prefix(env_file: Path) -> None:
    env_file.write_text(
        "COMPOSE_PROJECT_NAME=pet-adoption\nPET_ADOPTION_LOGGING__LEVEL=DEBUG\n"
    )
    assert get_settings().logging.level == "DEBUG"


def test_settings_are_read_without_the_data_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PET_ADOPTION_PATHS__DATA", str(tmp_path / "missing.csv"))
    assert get_settings().paths.data == tmp_path / "missing.csv"


def test_metrics_receiver_is_absent_by_default() -> None:
    assert get_settings().telemetry.endpoint is None


def test_metrics_receiver_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint = "http://prometheus:9090/api/v1/otlp/v1/metrics"
    monkeypatch.setenv("PET_ADOPTION_TELEMETRY__ENDPOINT", endpoint)
    assert str(get_settings().telemetry.endpoint) == endpoint


def test_invalid_metrics_receiver_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PET_ADOPTION_TELEMETRY__ENDPOINT", "prometheus:9090")
    with pytest.raises(ValueError, match="telemetry.endpoint"):
        get_settings()


def test_prediction_database_is_absent_by_default() -> None:
    assert get_settings().predictions.database_url is None


def test_prediction_database_comes_from_the_environment_as_a_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = "postgresql+psycopg://pet_adoption:senha@postgres:5432/predictions"
    monkeypatch.setenv("PET_ADOPTION_PREDICTIONS__DATABASE_URL", url)

    database_url = get_settings().predictions.database_url

    assert database_url is not None
    assert database_url.get_secret_value() == url
    assert "senha" not in str(get_settings().predictions)


def test_invalid_value_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PET_ADOPTION_LOGGING__FORMAT", "xml")
    with pytest.raises(ValueError, match="logging.format"):
        get_settings()


@pytest.mark.parametrize(
    "path", sorted(EXPERIMENTS.glob("*.yaml")), ids=lambda path: path.name
)
def test_versioned_experiments_are_valid(path: Path) -> None:
    assert isinstance(load_experiment(path), ExperimentSettings)


def test_experiment_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "experiment.yaml"
    path.write_text(RANDOM_FOREST)

    experiment = load_experiment(path)

    assert experiment.seed == 42
    assert experiment.model.name == "random_forest"
    assert experiment.model.n_estimators == 300


@pytest.mark.parametrize(
    ("line", "wrong_line", "error"),
    [
        ("name: random_forest", "name: gradient_boosting", "union_tag_invalid"),
        ("n_estimators: 300", "n_estimatorz: 300", "extra_forbidden"),
        ("min_samples_leaf: 5", "min_samples_leaf: 0", "greater_than_equal"),
    ],
)
def test_invalid_experiment_is_rejected(
    tmp_path: Path, line: str, wrong_line: str, error: str
) -> None:
    path = tmp_path / "experiment.yaml"
    path.write_text(RANDOM_FOREST.replace(line, wrong_line))

    with pytest.raises(ValidationError, match=error):
        load_experiment(path)


def test_overrides_win_over_the_file_and_keep_the_rest(tmp_path: Path) -> None:
    path = tmp_path / "experiment.yaml"
    path.write_text(RANDOM_FOREST)

    experiment = load_experiment(path, {"model": {"n_estimators": 50}})

    assert experiment.model.name == "random_forest"
    assert experiment.model.n_estimators == 50
    assert experiment.model.min_samples_leaf == 5


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"model": {"n_estimatorz": 50}}, "extra_forbidden"),
        ({"model": {"n_estimators": "muitas"}}, "int_parsing"),
        ({"model": {"name": "dummy"}}, "extra_forbidden"),
    ],
)
def test_invalid_overrides_are_rejected(
    tmp_path: Path, overrides: dict[str, Any], error: str
) -> None:
    path = tmp_path / "experiment.yaml"
    path.write_text(RANDOM_FOREST)

    with pytest.raises(ValidationError, match=error):
        load_experiment(path, overrides)


def test_experiment_ignores_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SEED", "7")
    monkeypatch.setenv("PET_ADOPTION_SEED", "7")
    path = tmp_path / "experiment.yaml"
    path.write_text(RANDOM_FOREST)

    assert load_experiment(path).seed == 42


def test_missing_experiment_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="experimento"):
        load_experiment(tmp_path / "missing.yaml")


def test_selection_rule_comes_only_from_its_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FOLDS", "3")
    monkeypatch.setenv("PET_ADOPTION_FOLDS", "3")

    selection = SelectionSettings()

    assert (selection.metric, selection.folds, selection.seed) == ("roc_auc", 5, 42)


def test_tuning_comes_from_its_file_with_paths_from_the_root() -> None:
    tuning = TuningSettings()

    assert len(tuning.models) == 6
    assert "dummy" not in tuning.models
    assert tuning.storage == EXPERIMENTS.parents[1] / "optuna.db"
    assert tuning.output == EXPERIMENTS / "tuned.yaml"


def test_monitoring_rules_come_only_from_their_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DRIFT_SHARE", "0.9")
    monkeypatch.setenv("PET_ADOPTION_DRIFT_SHARE", "0.9")

    rules = MonitoringSettings()

    file = yaml.safe_load((EXPERIMENTS.parent / "monitoring.yaml").read_text())
    assert rules.drift_share == file["drift_share"]
    assert rules.numerical.method == file["numerical"]["method"]
    assert rules.segments == file["segments"]


@pytest.mark.parametrize(
    "change",
    [
        {"drift_share": 0},
        {"segments": ["raca"]},
        {"numerical": {"method": "ks", "threshold": 0.1}},
        {"categorical": {"method": "psi", "threshold": 0}},
    ],
)
def test_invalid_monitoring_rule_is_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        MonitoringSettings(**change)


def test_svm_rejects_a_negative_gamma(tmp_path: Path) -> None:
    path = tmp_path / "experiment.yaml"
    path.write_text("seed: 42\nmodel:\n  name: svm\n  C: 1.0\n  gamma: -0.1\n")

    with pytest.raises(ValidationError, match="greater_than"):
        load_experiment(path)
