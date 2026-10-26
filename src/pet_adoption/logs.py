"""Configuração dos registros (logs) do `pet-adoption`."""

__all__ = ["configure_logging"]

import logging
import sys

import structlog
from structlog.typing import Processor

from pet_adoption.config import LoggingSettings


def configure_logging(settings: LoggingSettings) -> None:
    """Configura o nível, o formato e o destino dos registros.

    Chamada uma vez, pelo programa que roda, e nunca ao importar o pacote. Os
    eventos do structlog e os do módulo `logging`, usado pelas dependências,
    passam pelos mesmos processadores e saem na saída de erro, no formato da
    configuração.

    Args:
        settings: o nível mínimo e o formato, `console` ou `json`.
    """
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
    ]
    rendering: list[Processor] = (
        [structlog.processors.format_exc_info, structlog.processors.JSONRenderer()]
        if settings.format == "json"
        else [structlog.dev.ConsoleRenderer()]
    )
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
    )
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                *rendering,
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.level)
