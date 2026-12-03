"""Testes da configuração dos registros."""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import structlog
from pydantic import ValidationError

from pet_adoption.config import LoggingSettings
from pet_adoption.logs import configure_logging


def logging_settings(**changes: Any) -> LoggingSettings:
    """A configuração dos registros em JSON, sem arquivo, com as mudanças do teste."""
    values = {
        "level": "INFO",
        "format": "json",
        "file": None,
        "max_bytes": 1_000_000,
        "backups": 3,
    }
    return LoggingSettings(**(values | changes))


def test_json_format_writes_one_json_line_per_event(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(logging_settings())

    structlog.get_logger("test").info("listings_loaded", rows=3)

    event = json.loads(capsys.readouterr().err)
    assert (event["event"], event["rows"], event["level"]) == (
        "listings_loaded",
        3,
        "info",
    )


@pytest.mark.parametrize(
    ("log", "severity"),
    [
        (lambda: structlog.get_logger("test").warning("slow_request"), "WARNING"),
        # os eventos do módulo logging, como os das dependências
        (lambda: logging.getLogger("dependency").error("startup_failed"), "ERROR"),
    ],
    ids=["structlog", "logging"],
)
def test_json_format_writes_the_severity_read_by_the_cloud(
    capsys: pytest.CaptureFixture[str], log: Callable[[], None], severity: str
) -> None:
    configure_logging(logging_settings())

    log()

    assert json.loads(capsys.readouterr().err)["severity"] == severity


def test_console_format_writes_a_readable_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(logging_settings(format="console"))

    structlog.get_logger("test").info("listings_loaded", rows=3)

    line = capsys.readouterr().err
    assert "listings_loaded" in line
    assert "rows" in line


def test_events_below_the_level_are_not_written(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(logging_settings(level="WARNING"))

    structlog.get_logger("test").info("listings_loaded", rows=3)

    assert capsys.readouterr().err == ""


def test_json_format_writes_the_traceback_of_an_exception(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(logging_settings())

    try:
        raise ValueError("modelo indisponível")
    except ValueError:
        structlog.get_logger("test").exception("prediction_failed")

    event = json.loads(capsys.readouterr().err)
    assert "ValueError: modelo indisponível" in event["exception"]


def test_without_a_file_the_events_only_go_to_stderr(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    configure_logging(logging_settings())

    structlog.get_logger("test").info("listings_loaded", rows=3)

    assert "listings_loaded" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_the_file_receives_json_even_with_the_console_format(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "logs" / "api.log"
    configure_logging(logging_settings(format="console", file=path))

    structlog.get_logger("test").info("listings_loaded", rows=3)

    event = json.loads(path.read_text(encoding="utf-8"))
    assert (event["event"], event["rows"]) == ("listings_loaded", 3)
    assert "listings_loaded" in capsys.readouterr().err


def test_the_file_rotates_and_keeps_the_configured_backups(tmp_path: Path) -> None:
    path = tmp_path / "api.log"
    configure_logging(logging_settings(file=path, max_bytes=500, backups=2))

    logger = structlog.get_logger("test")
    for row in range(50):
        logger.info("listing_received", row=row)

    names = sorted(file.name for file in tmp_path.iterdir())
    assert names == ["api.log", "api.log.1", "api.log.2"]
    assert all(file.stat().st_size <= 500 for file in tmp_path.iterdir())


@pytest.mark.parametrize("field", ["max_bytes", "backups"])
def test_the_rotation_needs_positive_values(field: str) -> None:
    with pytest.raises(ValidationError, match=field):
        logging_settings(**{field: 0})
