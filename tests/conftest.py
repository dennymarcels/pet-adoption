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
from fastapi.testclient import TestClient
from hypothesis import settings
from mlflow import MlflowClient
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from ui_settings import get_settings as get_ui_settings

from pet_adoption.config import (
    ExperimentSettings,
    LogisticRegressionSettings,
    Settings,
    get_settings,
)
from pet_adoption.data.clean import add_target
from pet_adoption.models.persist import save_experiment, save_model
from pet_adoption.models.registry import log_evaluation
from pet_adoption.models.train import train
from pet_adoption.serving.api import create_app
from pet_adoption.serving.inference import InferenceModel, load_inference_model
from pipelines import telemetry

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


def points(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """Os pontos de uma métrica, lidos agora do leitor em memória."""
    data = reader.get_metrics_data()
    # sem nenhuma medida, o leitor não tem o que devolver
    if data is None:
        return []
    return [
        point
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
        if metric.name == name
        for point in metric.data.data_points
    ]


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
    """Fábrica de anúncios preparados, como os grava o comando `prepare`: com o alvo.

    Recebe as mesmas mudanças da fábrica de anúncios.
    """

    def factory(*changes: dict[str, Any]) -> pd.DataFrame:
        return add_target(make_listings(*changes))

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
def without_dotenv(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Isola os testes do `.env` de quem desenvolve, como o banco das predições.

    Sem isto, a API dos testes gravaria as predições no Postgres local. Os
    testes do modelo continuam lendo o `.env`: eles usam o servidor do MLflow.
    """
    if request.node.get_closest_marker("model") is None:
        monkeypatch.setitem(Settings.model_config, "env_file", None)


@pytest.fixture(autouse=True)
def fresh_settings() -> Iterator[None]:
    """Limpa o cache das 2 configurações, a do pacote e a da interface, a cada teste."""
    get_settings.cache_clear()
    get_ui_settings.cache_clear()
    yield
    get_settings.cache_clear()
    get_ui_settings.cache_clear()


@pytest.fixture(autouse=True)
def fresh_logging() -> Iterator[None]:
    """Desfaz, depois de cada teste, a configuração e o contexto dos registros.

    Um comando chamado pelo `CliRunner` liga os registros à saída de erro da
    chamada, que se fecha no fim dela: sem isto, os testes seguintes escrevem
    num arquivo fechado. O contexto, como o identificador da execução do
    MLflow, também passaria de um teste ao seguinte.
    """
    yield
    # fecha os arquivos que um teste abriu, como o dos registros com rotação
    for handler in logging.getLogger().handlers:
        handler.close()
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
    for experiment in (
        "pet-adoption",
        "pet-adoption-tuning",
        "pet-adoption-monitoring",
    ):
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


@pytest.fixture
def registered(
    experiment: ExperimentSettings,
    make_prepared_data: ListingFactory,
    mlflow_uri: str,
    tmp_path: Path,
) -> None:
    """Um modelo registrado pela etapa `evaluate`, com o alias `@challenger`.

    Parte dos anúncios do treino não diz a vacinação: o modelo aprende o que
    fazer com o campo ausente.
    """
    data = make_prepared_data(
        *[{"porte": "Pequeno", "adotado_rapido": "Sim"}] * 15,
        *[{"porte": "Grande", "adotado_rapido": "Nao", "vacinado": None}] * 15,
    )
    model = train(data, experiment)
    model_path = tmp_path / "model.skops"
    save_model(model, model_path)
    save_experiment(experiment, model_path.with_suffix(".yaml"))
    log_evaluation(
        get_settings().mlflow,
        model,
        {"roc_auc": 0.7},
        data,
        model_path=model_path,
        data_path=model_path,
    )


@pytest.fixture
def champion(registered: None, mlflow_uri: str) -> InferenceModel:
    """O modelo registrado, promovido a `@champion`, como a API o carrega."""
    MlflowClient(mlflow_uri).set_registered_model_alias("pet-adoption", "champion", "1")
    return load_inference_model(mlflow_uri, "pet-adoption")


@pytest.fixture
def client(champion: InferenceModel) -> Iterator[TestClient]:
    """A API no ar, com o modelo carregado na inicialização."""
    with TestClient(create_app()) as client:
        yield client


@pytest.fixture
def flow_metrics(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemoryMetricReader]:
    """O leitor das métricas que os fluxos enviam, no lugar do receptor."""
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    # o envio do fim da execução desliga o provedor, e o leitor não leria mais
    monkeypatch.setattr(provider, "shutdown", lambda: None)
    monkeypatch.setattr(telemetry, "create_meter_provider", lambda *_: provider)
    yield reader
    MeterProvider.shutdown(provider)
