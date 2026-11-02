"""Testes da configuração em camadas."""

import os
from pathlib import Path

import pytest

from pet_adoption.config import Settings, get_settings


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


def test_dotenv_ignores_variables_without_the_prefix(env_file: Path) -> None:
    env_file.write_text(
        "COMPOSE_PROJECT_NAME=pet-adoption\nPET_ADOPTION_LOGGING__LEVEL=DEBUG\n"
    )
    assert get_settings().logging.level == "DEBUG"


def test_invalid_value_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PET_ADOPTION_LOGGING__FORMAT", "xml")
    with pytest.raises(ValueError, match="logging.format"):
        get_settings()
