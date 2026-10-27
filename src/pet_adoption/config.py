"""Configuração do projeto, lida em camadas e validada."""

__all__ = ["PathsSettings", "LoggingSettings", "Settings", "get_settings"]

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, FilePath, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

# Raiz do repositório, na instalação de desenvolvimento (src/pet_adoption/config.py).
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class PathsSettings(BaseModel):
    """Caminhos usados pelo pipeline, obrigatórios: vêm de `configs/base.yaml`."""

    data: FilePath
    model: Path
    quarantine: Path

    @field_validator("data", "model", "quarantine", mode="before")
    @classmethod
    def resolve_from_root(cls, value: str | Path) -> Path:
        """Interpreta os caminhos relativos a partir da raiz do repositório."""
        path = Path(value)
        return path if path.is_absolute() else _PROJECT_ROOT / path


class LoggingSettings(BaseModel):
    """Registros do programa, obrigatórios: vêm de `configs/base.yaml`."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    # console: legível no terminal; json: uma linha por evento, para máquinas
    format: Literal["console", "json"]


class Settings(BaseSettings):
    """Configuração do `pet-adoption`.

    As fontes, da mais forte para a mais fraca: variáveis de ambiente, o
    arquivo `.env`, o arquivo `configs/base.yaml` e os valores padrão.
    """

    model_config = SettingsConfigDict(
        env_prefix="PET_ADOPTION_",
        env_nested_delimiter="__",
        env_file=_PROJECT_ROOT / ".env",
        dotenv_filtering="match_prefix",
        yaml_file=_PROJECT_ROOT / "configs" / "base.yaml",
    )

    paths: PathsSettings
    logging: LoggingSettings
    # Chave de acesso à API de predição: um segredo, lido do .env ou do ambiente,
    # nunca do arquivo versionado. Reservada para a API, ainda não usada.
    api_key: SecretStr | None = None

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
def get_settings() -> Settings:
    """Lê a configuração uma vez só e devolve sempre a mesma instância."""
    return Settings()
