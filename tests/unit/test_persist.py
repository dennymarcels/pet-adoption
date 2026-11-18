"""Testes da gravação e da leitura do modelo."""

from pathlib import Path

import yaml
from conftest import ListingFactory

from pet_adoption.config import ExperimentSettings, load_experiment
from pet_adoption.features.columns import FEATURES
from pet_adoption.models.persist import load_model, save_experiment, save_model
from pet_adoption.models.train import train


def test_saved_model_is_loaded_back_and_predicts_the_same(
    experiment: ExperimentSettings,
    make_prepared_data: ListingFactory,
    tmp_path: Path,
) -> None:
    data = make_prepared_data({"adotado_rapido": "Sim"}, {"adotado_rapido": "Nao"})
    model = train(data, experiment)
    path = tmp_path / "new-folder" / "model.joblib"

    save_model(model, path)

    loaded = load_model(path)
    assert (
        loaded.predict_proba(data[FEATURES]) == model.predict_proba(data[FEATURES])
    ).all()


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
