"""Testes da gravação e da leitura do modelo."""

from pathlib import Path

import optuna
import pytest
import skops.io
import yaml
from conftest import EXPERIMENTS, ListingFactory
from skops.io.exceptions import UntrustedTypesFoundException

from pet_adoption.config import ExperimentSettings, TuningSettings, load_experiment
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.models.persist import load_model, save_experiment, save_model
from pet_adoption.models.train import train
from pet_adoption.models.tune import suggest_experiment


def test_saved_model_is_loaded_back_and_predicts_the_same(
    experiment: ExperimentSettings,
    make_prepared_data: ListingFactory,
    tmp_path: Path,
) -> None:
    data = make_prepared_data({"adotado_rapido": "Sim"}, {"adotado_rapido": "Nao"})
    model = train(data, experiment)
    path = tmp_path / "new-folder" / "model.skops"

    save_model(model, path)

    loaded = load_model(path)
    assert (
        loaded.predict_proba(data[INPUT_COLUMNS])
        == model.predict_proba(data[INPUT_COLUMNS])
    ).all()


# cada algoritmo da busca, e a referência, guardam tipos próprios no arquivo
@pytest.mark.parametrize("algorithm", ["dummy", *TuningSettings().models])
def test_model_of_each_algorithm_is_saved_and_loaded_back(
    algorithm: str, make_prepared_data: ListingFactory, tmp_path: Path
) -> None:
    # anúncios a mais que o maior número de vizinhos do espaço do KNN
    data = make_prepared_data(
        *[{"porte": "Pequeno", "adotado_rapido": "Sim"}] * 60,
        *[{"porte": "Grande", "adotado_rapido": "Nao"}] * 60,
    )
    if algorithm == "dummy":
        experiment = load_experiment(EXPERIMENTS / "dummy.yaml")
    else:
        study = optuna.create_study()
        study.enqueue_trial({"model": algorithm})
        experiment = suggest_experiment(study.ask(), TuningSettings())
    model = train(data, experiment)
    path = tmp_path / "model.skops"

    save_model(model, path)

    loaded = load_model(path)
    assert (
        loaded.predict_proba(data[INPUT_COLUMNS])
        == model.predict_proba(data[INPUT_COLUMNS])
    ).all()


def test_file_with_an_unknown_type_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "model.skops"
    skops.io.dump({"model": Path("x")}, path)

    with pytest.raises(UntrustedTypesFoundException, match="pathlib"):
        load_model(path)


def test_saved_experiment_is_a_valid_experiment(
    experiment: ExperimentSettings, tmp_path: Path
) -> None:
    path = tmp_path / "new-folder" / "model.yaml"

    save_experiment(experiment, path)

    assert yaml.safe_load(path.read_text()) == {
        "seed": 42,
        "model": {"name": "logistic_regression", "C": 1.0, "max_iter": 2000},
    }
    assert load_experiment(path).model_dump() == experiment.model_dump()
