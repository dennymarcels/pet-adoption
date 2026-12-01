"""Configuração dos registros (logs) do `pet-adoption`."""

__all__ = ["configure_logging"]

import logging
import sys
from logging.handlers import RotatingFileHandler

import structlog
from structlog.typing import Processor

from pet_adoption.config import LoggingSettings


def configure_logging(settings: LoggingSettings) -> None:
    """Configura o nível, o formato e os destinos dos registros.

    Chamada uma vez, pelo programa que roda, e nunca ao importar o pacote. Os
    eventos do structlog e os do módulo `logging`, usado pelas dependências,
    passam pelos mesmos processadores e saem na saída de erro, no formato da
    configuração. Com um arquivo na configuração, eles também vão para ele,
    sempre em JSON, com rotação por tamanho.

    Args:
        settings: o nível mínimo, o formato, `console` ou `json`, e o arquivo,
            com o tamanho da rotação e o número de arquivos antigos.
    """
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
    ]
    json: list[Processor] = [
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ]
    rendering: list[Processor] = (
        json if settings.format == "json" else [structlog.dev.ConsoleRenderer()]
    )
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
    )
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_formatter(shared, rendering))
    handlers: list[logging.Handler] = [handler]
    if settings.file is not None:
        settings.file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            settings.file,
            maxBytes=settings.max_bytes,
            backupCount=settings.backups,
            encoding="utf-8",
        )
        # o arquivo é lido por máquinas: sempre em JSON, sem os códigos de cor
        file_handler.setFormatter(_formatter(shared, json))
        handlers.append(file_handler)
    root = logging.getLogger()
    # uma configuração nova fecha os arquivos da anterior
    for old in root.handlers:
        old.close()
    root.handlers = handlers
    root.setLevel(settings.level)


def _formatter(
    shared: list[Processor], rendering: list[Processor]
) -> structlog.stdlib.ProcessorFormatter:
    """Cria o formatador de um destino: os processadores comuns e a saída dele."""
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            *rendering,
        ],
    )
