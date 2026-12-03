"""Testes da configuração da interface."""

import json
from pathlib import Path

import pytest
import structlog
from ui_settings import LoggingSettings, UISettings, configure_logging, get_settings

from pet_adoption.config import Settings


def test_settings_come_from_the_file() -> None:
    settings = get_settings()

    assert settings.api_url == "http://127.0.0.1:8000"
    assert settings.threshold == 0.5
    assert settings.template.name == "listing_template.j2"
    assert settings.template.is_file()


def test_environment_variable_overrides_the_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LISTING_GENERATOR_API_URL", "http://api:8000")
    monkeypatch.setenv("LISTING_GENERATOR_LOGGING__FORMAT", "json")

    settings = get_settings()

    assert settings.api_url == "http://api:8000"
    assert settings.logging.format == "json"


def test_package_and_interface_share_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "PET_ADOPTION_LOGGING__LEVEL=DEBUG\nLISTING_GENERATOR_TIMEOUT=2\n",
        encoding="utf-8",
    )

    # cada configuração lê a variável dela e deixa a da outra de fora
    interface = UISettings(_env_file=env_file)
    package = Settings(_env_file=env_file)

    assert interface.timeout == 2
    assert package.logging.level == "DEBUG"


def test_logging_follows_the_level_and_the_format(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(LoggingSettings(level="WARNING", format="json"))
    logger = structlog.get_logger()

    logger.info("score_computed")
    logger.warning("api_call_failed")

    (line,) = capsys.readouterr().err.splitlines()
    event = json.loads(line)
    assert (event["event"], event["severity"]) == ("api_call_failed", "WARNING")
