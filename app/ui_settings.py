"""Configuração e registros do Gerador de Anúncios, a interface web do projeto.

A interface não importa o pacote `pet_adoption`: só fala com a API, por HTTP.
Por isso, a configuração e os registros dela ficam aqui, com as mesmas
ferramentas e as mesmas camadas do pacote, mas o prefixo próprio das variáveis
de ambiente, `LISTING_GENERATOR_`.
"""

__all__ = [
    "LoggingSettings",
    "SuggestionSettings",
    "UISettings",
    "get_settings",
    "configure_logging",
]

import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

import structlog
from pydantic import BaseModel, Field, FilePath, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)
from structlog.typing import EventDict, Processor

# Raiz do repositório: a interface fica em app/, ao lado de configs/.
_PROJECT_ROOT = Path(__file__).resolve().parents[1]


class LoggingSettings(BaseModel):
    """Registros da interface: o nível mínimo e o formato."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    # console: legível no terminal; json: uma linha por evento, para máquinas
    format: Literal["console", "json"]


class SuggestionSettings(BaseModel):
    """As sugestões de melhoria: os atributos que quem anuncia controla."""

    # cada atributo vira uma variação do anúncio, com uma mudança só
    attributes: list[
        Literal["nome", "taxa_adocao", "vacinado", "vermifugado", "castrado"]
    ] = Field(min_length=1)
    # o nome da variação de um anúncio sem nome: o modelo só olha se há nome
    example_name: str = Field(min_length=1)
    # a taxa da variação, uma fração da taxa do anúncio
    fee_factor: float = Field(gt=0, lt=1)
    # o ganho mínimo, em pontos percentuais, para a mudança virar sugestão
    min_gain: float = Field(ge=0)


class UISettings(BaseSettings):
    """Configuração do Gerador de Anúncios.

    As fontes, da mais forte para a mais fraca: variáveis de ambiente, o
    arquivo `.env`, o arquivo `configs/listing_generator.yaml` e os valores
    padrão.
    """

    model_config = SettingsConfigDict(
        env_prefix="LISTING_GENERATOR_",
        env_nested_delimiter="__",
        env_file=_PROJECT_ROOT / ".env",
        # o .env é o mesmo do pacote: as variáveis dele, com outro prefixo, ficam
        # de fora
        dotenv_filtering="match_prefix",
        yaml_file=_PROJECT_ROOT / "configs" / "listing_generator.yaml",
    )

    # o endereço da API de predição
    api_url: str
    # os segundos de espera por uma resposta da API
    timeout: float = Field(gt=0)
    # o modelo de texto do anúncio
    template: FilePath
    # o score a partir do qual o anúncio está ótimo
    threshold: float = Field(gt=0, lt=1)
    # os segundos em que o contrato e as predições ficam em cache
    cache_ttl: int = Field(ge=0)
    suggestions: SuggestionSettings
    logging: LoggingSettings

    @field_validator("template", mode="before")
    @classmethod
    def resolve_from_root(cls, value: str | Path) -> Path:
        """Interpreta o caminho relativo a partir da raiz do repositório."""
        path = Path(value)
        return path if path.is_absolute() else _PROJECT_ROOT / path

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Define a ordem das fontes: a primeira da lista vence."""
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            YamlConfigSettingsSource(settings_cls),
        )


@lru_cache
def get_settings() -> UISettings:
    """Lê a configuração uma vez só e devolve sempre a mesma instância."""
    return UISettings()


def configure_logging(settings: LoggingSettings) -> None:
    """Configura o nível e o formato dos registros da interface.

    Os eventos saem na saída de erro, no formato dos do pacote. Os registros do
    `httpx2` e do próprio Streamlit não passam por aqui: o evento da interface
    já diz o que a linha de cada requisição diria, com o identificador dela.

    Args:
        settings: o nível mínimo e o formato, `console` ou `json`.
    """
    rendering: list[Processor] = (
        [
            _add_severity,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ]
        if settings.format == "json"
        else [structlog.dev.ConsoleRenderer()]
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            *rendering,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(settings.level),
        logger_factory=structlog.PrintLoggerFactory(sys.stderr),
    )


# uma cópia da função de src/pet_adoption/logs.py, porque a imagem da interface
# não tem o pacote: mude as 2 juntas
def _add_severity(logger: object, method_name: str, event_dict: EventDict) -> EventDict:
    """Repete o nível no campo `severity`, o que o Cloud Logging lê como a gravidade.

    Sem ele, toda linha chega sem gravidade, e um filtro como `severity>=ERROR`
    não acha os erros da aplicação.
    """
    event_dict["severity"] = event_dict["level"].upper()
    return event_dict
