"""Testes do início de cada comando da linha de comando."""

from collections.abc import Iterator
from uuid import UUID

import pytest
import structlog
from pytest_mock import MockerFixture

from pet_adoption.cli import start
from pet_adoption.config import Settings


@pytest.fixture(autouse=True)
def empty_log_context() -> Iterator[None]:
    """Esvazia o contexto dos registros antes e depois de cada teste."""
    structlog.contextvars.clear_contextvars()
    yield
    structlog.contextvars.clear_contextvars()


def test_start_binds_the_command_and_a_run_id(mocker: MockerFixture) -> None:
    mocker.patch(
        "pet_adoption.cli.uuid4",
        return_value=UUID("1234abcd-0000-0000-0000-000000000000"),
    )

    settings = start("train")

    assert isinstance(settings, Settings)
    assert structlog.contextvars.get_contextvars() == {
        "command": "train",
        "run_id": "1234abcd",
    }
