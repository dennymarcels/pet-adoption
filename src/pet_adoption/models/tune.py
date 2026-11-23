"""Busca do algoritmo e dos hiperparâmetros com o Optuna, rastreada no MLflow."""

__all__ = ["suggest_experiment", "tune"]

from collections.abc import Callable
from typing import Any

import mlflow
import numpy as np
import optuna
import pandas as pd
import structlog
from optuna.trial import BaseTrial, FixedTrial

from pet_adoption.config import (
    ExperimentSettings,
    MlflowSettings,
    SelectionSettings,
    TuningSettings,
)
from pet_adoption.models.evaluate import evaluate_folds
from pet_adoption.models.persist import save_experiment
from pet_adoption.models.registry import experiment_params

_logger = structlog.get_logger(__name__)


# o espaço de busca de cada algoritmo: os nomes levam o algoritmo, porque o
# mesmo hiperparâmetro (o C, por exemplo) tem intervalos diferentes em cada um
def _logistic_regression(trial: BaseTrial) -> dict[str, Any]:
    return {
        "C": trial.suggest_float("logistic_regression.C", 1e-3, 1e2, log=True),
        "max_iter": 2000,
    }


def _random_forest(trial: BaseTrial) -> dict[str, Any]:
    return {
        "n_estimators": trial.suggest_int("random_forest.n_estimators", 100, 500),
        "min_samples_leaf": trial.suggest_int("random_forest.min_samples_leaf", 1, 20),
        "max_depth": trial.suggest_categorical(
            "random_forest.max_depth", [None, 5, 10, 20]
        ),
    }


def _extra_trees(trial: BaseTrial) -> dict[str, Any]:
    return {
        "n_estimators": trial.suggest_int("extra_trees.n_estimators", 100, 500),
        "min_samples_leaf": trial.suggest_int("extra_trees.min_samples_leaf", 1, 20),
        "max_depth": trial.suggest_categorical(
            "extra_trees.max_depth", [None, 5, 10, 20]
        ),
    }


def _hist_gradient_boosting(trial: BaseTrial) -> dict[str, Any]:
    return {
        "learning_rate": trial.suggest_float(
            "hist_gradient_boosting.learning_rate", 0.01, 0.3, log=True
        ),
        "max_iter": trial.suggest_int("hist_gradient_boosting.max_iter", 50, 500),
        "min_samples_leaf": trial.suggest_int(
            "hist_gradient_boosting.min_samples_leaf", 5, 100, log=True
        ),
    }


def _knn(trial: BaseTrial) -> dict[str, Any]:
    return {
        "n_neighbors": trial.suggest_int("knn.n_neighbors", 5, 100, log=True),
        "weights": trial.suggest_categorical("knn.weights", ["uniform", "distance"]),
    }


def _svm(trial: BaseTrial) -> dict[str, Any]:
    return {
        "C": trial.suggest_float("svm.C", 1e-2, 1e2, log=True),
        "gamma": trial.suggest_float("svm.gamma", 1e-4, 1e-1, log=True),
    }


_SPACES: dict[str, Callable[[BaseTrial], dict[str, Any]]] = {
    "logistic_regression": _logistic_regression,
    "random_forest": _random_forest,
    "extra_trees": _extra_trees,
    "hist_gradient_boosting": _hist_gradient_boosting,
    "knn": _knn,
    "svm": _svm,
}


def suggest_experiment(
    trial: optuna.Trial, tuning: TuningSettings
) -> ExperimentSettings:
    """Sorteia o algoritmo e, no espaço dele, os hiperparâmetros de uma tentativa.

    Args:
        trial: a tentativa do Optuna, que guarda o que foi sorteado.
        tuning: os algoritmos candidatos e a semente dos modelos.

    Returns:
        O experimento da tentativa, validado como os arquivos de experimento.
    """
    name = trial.suggest_categorical("model", tuning.models)
    return ExperimentSettings(
        seed=tuning.seed, model={"name": name, **_SPACES[name](trial)}
    )


def tune(
    settings: MlflowSettings,
    tuning: TuningSettings,
    selection: SelectionSettings,
    train_data: pd.DataFrame,
) -> ExperimentSettings:
    """Busca o melhor experimento e o grava como um arquivo de experimento.

    Cada tentativa é avaliada pela validação cruzada da regra de seleção, só
    no conjunto de treino, uma dobra por vez: a tentativa abaixo da mediana
    das anteriores na mesma dobra é podada. O estudo fica num banco e continua
    de onde parou, até completar as tentativas. Cada busca é uma execução no
    MLflow, com uma execução aninhada por tentativa, inclusive as podadas.

    Args:
        settings: o endereço do servidor e o experimento das buscas no MLflow.
        tuning: os algoritmos, as tentativas, a semente e o estudo.
        selection: a métrica, as dobras e a semente das dobras.
        train_data: anúncios de treino, com os campos do contrato de entrada e
            o alvo.

    Returns:
        O melhor experimento do estudo, já gravado em `tuning.output`.
    """
    # os registros do Optuna saem no destino e no formato do projeto
    optuna.logging.disable_default_handler()
    optuna.logging.enable_propagation()
    study = optuna.create_study(
        study_name=tuning.study,
        storage=f"sqlite:///{tuning.storage}",
        load_if_exists=True,
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=tuning.seed),
        # só poda depois da 2ª dobra: uma dobra sozinha varia demais
        pruner=optuna.pruners.MedianPruner(n_warmup_steps=1),
    )

    def objective(trial: optuna.Trial) -> float:
        experiment = suggest_experiment(trial, tuning)
        with mlflow.start_run(run_name=f"trial-{trial.number}", nested=True):
            mlflow.log_params(experiment_params(experiment))
            scores: list[float] = []
            for fold in evaluate_folds(experiment, train_data, selection):
                scores.append(fold[selection.metric])
                trial.report(float(np.mean(scores)), step=len(scores) - 1)
                if trial.should_prune():
                    break
            pruned = len(scores) < selection.folds
            mlflow.log_metric(selection.metric, float(np.mean(scores)))
            mlflow.set_tag("state", "pruned" if pruned else "complete")
        if pruned:
            raise optuna.TrialPruned()
        return float(np.mean(scores))

    mlflow.set_tracking_uri(settings.tracking_uri)
    mlflow.set_experiment(settings.tuning_experiment)
    with mlflow.start_run(run_name=tuning.study):
        mlflow.log_params({"trials": tuning.trials, "metric": selection.metric})
        # retomado, o estudo só completa as tentativas que faltam para o total
        study.optimize(
            objective,
            n_trials=tuning.trials,
            callbacks=[optuna.study.MaxTrialsCallback(tuning.trials, states=None)],
        )
        best = ExperimentSettings(
            seed=tuning.seed,
            model={"name": study.best_params["model"], **_hyperparameters(study)},
        )
        save_experiment(best, tuning.output)
        mlflow.log_metric(selection.metric, study.best_value)
        mlflow.log_params(
            {f"best.{name}": value for name, value in experiment_params(best).items()}
        )
        mlflow.log_artifact(str(tuning.output))
    _logger.info(
        "tuning_finished",
        trials=len(study.trials),
        best_trial=study.best_trial.number,
        best_value=round(study.best_value, 3),
        model=best.model.name,
    )
    return best


def _hyperparameters(study: optuna.Study) -> dict[str, Any]:
    """Os hiperparâmetros da melhor tentativa, sem o prefixo do algoritmo."""
    trial = study.best_trial
    space = _SPACES[trial.params["model"]]
    # o espaço repetido sobre a melhor tentativa devolve também os valores fixos
    return space(FixedTrial(trial.params))
