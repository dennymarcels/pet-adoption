"""Fixtures compartilhadas pelos testes."""

import logging
import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import structlog
from hypothesis import settings
from mlflow import MlflowClient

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
    """Desfaz, depois de cada teste, a configuração e o contexto dos registros.

    Um comando chamado pelo `CliRunner` liga os registros à saída de erro da
    chamada, que se fecha no fim dela: sem isto, os testes seguintes escrevem
    num arquivo fechado. O contexto, como o identificador da execução do
    MLflow, também passaria de um teste ao seguinte.
    """
    yield
    logging.getLogger().handlers.clear()
    structlog.reset_defaults()
    structlog.contextvars.clear_contextvars()


@pytest.fixture(scope="session")
def empty_mlflow_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Um banco do MLflow vazio, criado uma vez: as tabelas levam segundos."""
    path = tmp_path_factory.mktemp("mlflow") / "mlflow.db"
    MlflowClient(f"sqlite:///{path}").search_experiments()
    return path


@pytest.fixture
def mlflow_uri(
    empty_mlflow_db: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> str:
    """Um MLflow próprio do teste, sem servidor: um banco SQLite e uma pasta.

    O endereço vai para a configuração, pela variável de ambiente, e os
    experimentos do projeto já existem, com os artefatos na pasta temporária.
    """
    path = tmp_path / "mlflow.db"
    shutil.copy(empty_mlflow_db, path)
    uri = f"sqlite:///{path}"
    for experiment in ("pet-adoption", "pet-adoption-tuning"):
        MlflowClient(uri).create_experiment(
            experiment, artifact_location=(tmp_path / experiment).as_uri()
        )
    monkeypatch.setenv("PET_ADOPTION_MLFLOW__TRACKING_URI", uri)
    # uma fixture anterior pode ter lido a configuração sem o endereço
    get_settings.cache_clear()
    return uri


@pytest.fixture
def separable_data(make_prepared_data: ListingFactory) -> pd.DataFrame:
    """Dados que o porte separa: a regressão logística vence a referência com folga."""
    return make_prepared_data(
        *[{"porte": "Pequeno", "adotado_rapido": "Sim"}] * 15,
        *[{"porte": "Grande", "adotado_rapido": "Nao"}] * 15,
    )
