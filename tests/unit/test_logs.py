"""Testes da configuração dos registros."""

import json

import pytest
import structlog

from pet_adoption.config import LoggingSettings
from pet_adoption.logs import configure_logging


def test_json_format_writes_one_json_line_per_event(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(LoggingSettings(level="INFO", format="json"))

    structlog.get_logger("test").info("listings_loaded", rows=3)

    event = json.loads(capsys.readouterr().err)
    assert (event["event"], event["rows"], event["level"]) == (
        "listings_loaded",
        3,
        "info",
    )


def test_console_format_writes_a_readable_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(LoggingSettings(level="INFO", format="console"))

    structlog.get_logger("test").info("listings_loaded", rows=3)

    line = capsys.readouterr().err
    assert "listings_loaded" in line
    assert "rows" in line


def test_events_below_the_level_are_not_written(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(LoggingSettings(level="WARNING", format="json"))

    structlog.get_logger("test").info("listings_loaded", rows=3)

    assert capsys.readouterr().err == ""


def test_json_format_writes_the_traceback_of_an_exception(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(LoggingSettings(level="INFO", format="json"))

    try:
        raise ValueError("modelo indisponível")
    except ValueError:
        structlog.get_logger("test").exception("prediction_failed")

    event = json.loads(capsys.readouterr().err)
    assert "ValueError: modelo indisponível" in event["exception"]
