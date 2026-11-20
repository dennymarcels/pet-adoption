"""Fixtures compartilhadas pelos testes."""

import logging
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import structlog
from hypothesis import settings

from pet_adoption.config import (
    ExperimentSettings,
    LogisticRegressionSettings,
    get_settings,
)
from pet_adoption.data.clean import add_target, clean
from pet_adoption.features.derive import add_derived_features

# perfis dos testes baseados em propriedades: o padrão, com 100 exemplos, no dia
# a dia; o "ci", com mais exemplos e sem limite de tempo, na integração contínua
settings.register_profile("ci", max_examples=1000, deadline=None)
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "default"))

# um anúncio válido, no formato da base, que cada teste ajusta no que importa
VALID_LISTING: dict[str, Any] = {
    "tipo": "Cachorro",
    "raca": "Vira-lata",
    "cor": "Caramelo",
    "porte": "Medio",
    "sexo": "Macho",
    "idade_meses": 24.0,
    "nome": "Rex",
    "vacinado": "Sim",
    "vermifugado": "Sim",
    "castrado": "Nao",
    "taxa_adocao": 50.0,
    "quantidade": 1,
    "descricao": "Brincalhão e carinhoso.",
    "dias_desde_listagem": 10.0,
    "adotado_rapido": "Sim",
}

ListingFactory = Callable[..., pd.DataFrame]

# os arquivos de experimento versionados no repositório
EXPERIMENTS = Path(__file__).parents[1] / "configs" / "experiments"


@pytest.fixture
def make_listings() -> ListingFactory:
    """Fábrica de anúncios: um por dicionário de mudanças, sobre o anúncio válido.

    Cada anúncio recebe uma identificação própria, a menos que a mudança a traga.
    """

    def factory(*changes: dict[str, Any]) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {"id_pet": f"P{number:05d}"} | VALID_LISTING | change
                for number, change in enumerate(changes or ({},), start=1)
            ]
        )

    return factory


@pytest.fixture
def make_prepared_data(make_listings: ListingFactory) -> ListingFactory:
    """Fábrica de dados tratados, com o alvo e os atributos derivados.

    Recebe as mesmas mudanças da fábrica de anúncios.
    """

    def factory(*changes: dict[str, Any]) -> pd.DataFrame:
        return add_derived_features(clean(add_target(make_listings(*changes))))

    return factory


@pytest.fixture
def experiment() -> ExperimentSettings:
    """Um experimento de exemplo: a regressão logística do notebook."""
    return ExperimentSettings(
        seed=42,
        model=LogisticRegressionSettings(
            name="logistic_regression", C=1.0, max_iter=2000
        ),
    )


@pytest.fixture(autouse=True)
def fresh_settings() -> Iterator[None]:
    """Limpa o cache da configuração antes e depois de cada teste."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def fresh_logging() -> Iterator[None]:
    """Desfaz, depois de cada teste, a configuração dos registros.

    Um comando chamado pelo `CliRunner` liga os registros à saída de erro da
    chamada, que se fecha no fim dela: sem isto, os testes seguintes escrevem
    num arquivo fechado.
    """
    yield
    logging.getLogger().handlers.clear()
    structlog.reset_defaults()
