"""Testes da leitura das sobrescritas da opção `--set`."""

import pytest
import typer

from pet_adoption.cli import parse_overrides


def test_overrides_are_nested_like_the_experiment_file() -> None:
    overrides = ["model.n_estimators=50", "model.min_samples_leaf=2", "seed=7"]

    assert parse_overrides(overrides) == {
        "model": {"n_estimators": 50, "min_samples_leaf": 2},
        "seed": 7,
    }


@pytest.mark.parametrize(
    ("text", "value"),
    [("null", None), ("0.5", 0.5), ("random_forest", "random_forest")],
)
def test_values_are_read_as_yaml(text: str, value: object) -> None:
    assert parse_overrides([f"model.field={text}"]) == {"model": {"field": value}}


def test_override_without_equals_is_rejected() -> None:
    with pytest.raises(typer.BadParameter, match="campo=valor"):
        parse_overrides(["seed"])
