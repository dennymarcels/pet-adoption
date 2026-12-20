"""API de predição: o modelo em produção servido por HTTP, com o FastAPI.

O modelo é carregado uma vez, na inicialização, pela interface de inferência:
se ele não carrega, a API não sobe. Cada resposta diz a versão do modelo e a
do pacote que a calcularam. Cada requisição recebe um identificador, devolvido
no cabeçalho `X-Request-ID` e presente em todos os registros dela. Com o
receptor das métricas na configuração, a API mede as requisições e as predições
e as envia a ele. Com o banco das predições na configuração, a API grava as
predições dos anúncios publicados, os que chegam com o identificador, antes de
responder; a falha na gravação não derruba a predição.
"""

__all__ = [
    "REQUEST_ID_HEADER",
    "create_app",
    "get_model",
    "get_metrics",
    "get_prediction_log",
    "to_frame",
    "decide",
    "predict",
    "predict_batch",
    "live",
    "ready",
    "correlate",
    "run",
]

import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, TypedDict
from uuid import uuid4

import numpy as np
import pandas as pd
import structlog
import uvicorn
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.responses import JSONResponse
from numpy.typing import NDArray
from opentelemetry.sdk.metrics import MeterProvider
from sqlalchemy.exc import SQLAlchemyError

from pet_adoption import __version__
from pet_adoption.config import get_settings
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.logs import configure_logging
from pet_adoption.monitoring.predictions import PredictionLog, create_prediction_log
from pet_adoption.serving.inference import InferenceModel, load_inference_model
from pet_adoption.serving.metrics import (
    PredictionMetrics,
    create_meter_provider,
    measure_process,
)
from pet_adoption.serving.schemas import (
    BatchPrediction,
    BatchRequest,
    Listing,
    Liveness,
    PetId,
    Prediction,
    Readiness,
)

REQUEST_ID_HEADER = "X-Request-ID"

# o identificador recebido só é usado se for curto e só tiver letras, números e
# hífen: o valor vai para os registros, e o cliente pode mandar qualquer coisa
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{1,64}")

# as sondas são chamadas a cada poucos segundos: ficam fora da linha da
# requisição nos registros e das métricas das requisições
_PROBES = "/health/"

_logger = structlog.get_logger(__name__)


class _State(TypedDict):
    """O estado da aplicação, entregue a cada requisição."""

    model: InferenceModel
    metrics: PredictionMetrics
    prediction_log: PredictionLog | None


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[_State]:
    """Carrega o modelo em produção antes de a API atender a primeira requisição.

    Com o banco das predições na configuração, cria a tabela, se ela não existe:
    sem o banco, a API sobe mesmo assim, e cada gravação que falhar é contada.
    Enquanto ela está de pé, mede a memória e a CPU do processo; ao parar, envia
    as métricas que ainda não foram enviadas e fecha as conexões com o banco.
    """
    settings = get_settings()
    model = load_inference_model(
        settings.mlflow.tracking_uri, settings.mlflow.model_name
    )
    provider: MeterProvider | None = app.state.meter_provider
    prediction_log = create_prediction_log(settings.predictions)
    if prediction_log is not None:
        try:
            prediction_log.create_table()
        except SQLAlchemyError:
            _logger.exception("prediction_table_not_created")
    try:
        with measure_process(provider):
            yield {
                "model": model,
                "metrics": PredictionMetrics(provider),
                "prediction_log": prediction_log,
            }
    finally:
        if provider is not None:
            provider.shutdown()
        if prediction_log is not None:
            prediction_log.dispose()


def get_model(request: Request) -> InferenceModel:
    """Entrega às rotas o modelo carregado na inicialização."""
    model: InferenceModel = request.state.model
    return model


Model = Annotated[InferenceModel, Depends(get_model)]


def get_metrics(request: Request) -> PredictionMetrics:
    """Entrega às rotas as métricas de domínio, criadas na inicialização."""
    metrics: PredictionMetrics = request.state.metrics
    return metrics


Metrics = Annotated[PredictionMetrics, Depends(get_metrics)]


def get_prediction_log(request: Request) -> PredictionLog | None:
    """Entrega às rotas o registro das predições, ou `None` sem o banco."""
    prediction_log: PredictionLog | None = request.state.prediction_log
    return prediction_log


Log = Annotated[PredictionLog | None, Depends(get_prediction_log)]

router = APIRouter(prefix="/v1")
# as sondas são da infraestrutura: fora da versão do contrato e da documentação
health = APIRouter(prefix="/health", include_in_schema=False)


def to_frame(listings: list[Listing]) -> pd.DataFrame:
    """Monta a tabela que o modelo recebe, como a de um CSV de anúncios.

    Args:
        listings: os anúncios validados.

    Returns:
        As colunas do contrato de entrada, na ordem, com os campos ausentes
        como `NaN`.
    """
    frame = pd.DataFrame([listing.model_dump() for listing in listings])
    return frame.reindex(columns=INPUT_COLUMNS).fillna(np.nan)


def decide(probabilities: NDArray[np.float64]) -> list[bool]:
    """Decide, pelo limiar da configuração, a adoção em até 30 dias.

    Args:
        probabilities: a probabilidade de adoção de cada anúncio.

    Returns:
        Para cada anúncio, na mesma ordem, se a probabilidade chega ao limiar.
    """
    predictions: list[bool] = (
        probabilities >= get_settings().serving.threshold
    ).tolist()
    return predictions


def _log_predictions(
    prediction_log: PredictionLog | None,
    metrics: PredictionMetrics,
    id_pets: list[str] | None,
    listings: pd.DataFrame,
    probabilities: NDArray[np.float64],
    predictions: list[bool],
    version: str,
) -> None:
    """Grava as predições dos anúncios publicados, sem derrubar a resposta.

    Sem o banco ou sem os identificadores (uma simulação, como as do Gerador de
    Anúncios), nada é gravado. A falha é registrada uma vez, com o erro, e as
    predições perdidas entram nas métricas.
    """
    if prediction_log is None or id_pets is None:
        return
    try:
        prediction_log.record(id_pets, listings, probabilities, predictions, version)
    except SQLAlchemyError:
        _logger.exception("predictions_not_recorded", count=len(id_pets))
        metrics.record_unrecorded(len(id_pets), version)


@router.post("/predict")
def predict(
    listing: Listing,
    model: Model,
    metrics: Metrics,
    prediction_log: Log,
    id_pet: Annotated[
        PetId | None,
        Query(
            description=(
                "O identificador do anúncio publicado: com ele, a predição é "
                "registrada para o monitoramento."
            )
        ),
    ] = None,
) -> Prediction:
    """Estima a probabilidade de o pet do anúncio ser adotado em até 30 dias."""
    listings = to_frame([listing])
    probabilities = model.predict_proba(listings)
    predictions = decide(probabilities)
    metrics.record(probabilities, predictions, model.version)
    _log_predictions(
        prediction_log,
        metrics,
        [id_pet] if id_pet else None,
        listings,
        probabilities,
        predictions,
        model.version,
    )
    (probability,) = probabilities
    (prediction,) = predictions
    return Prediction(
        probability=probability,
        prediction=prediction,
        model_version=model.version,
        package_version=__version__,
    )


@router.post("/predict/batch")
def predict_batch(
    batch: BatchRequest, model: Model, metrics: Metrics, prediction_log: Log
) -> BatchPrediction:
    """Estima a probabilidade de adoção em até 30 dias de cada anúncio do lote."""
    listings = to_frame(batch.listings)
    probabilities = model.predict_proba(listings)
    predictions = decide(probabilities)
    metrics.record(probabilities, predictions, model.version)
    _log_predictions(
        prediction_log,
        metrics,
        batch.id_pets,
        listings,
        probabilities,
        predictions,
        model.version,
    )
    return BatchPrediction(
        probabilities=probabilities.tolist(),
        predictions=predictions,
        model_version=model.version,
        package_version=__version__,
    )


@health.get("/live")
def live() -> Liveness:
    """Responde enquanto o processo atende, sem olhar o modelo."""
    return Liveness()


@health.get("/ready")
def ready(request: Request) -> Readiness:
    """Responde quando o modelo está carregado, e com o 503 quando não está."""
    model: InferenceModel | None = getattr(request.state, "model", None)
    if model is None:
        raise HTTPException(status_code=503, detail="O modelo não está carregado.")
    return Readiness(model_version=model.version)


async def correlate(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Identifica a requisição nos registros e registra a linha dela.

    O identificador é o do cabeçalho `X-Request-ID`, se for válido, ou um novo,
    e volta no cabeçalho da resposta. Uma exceção não tratada é registrada aqui,
    uma vez, com o *traceback*, e quem chamou recebe só o 500 e o identificador.
    """
    received = request.headers.get(REQUEST_ID_HEADER, "")
    request_id = received if _VALID_REQUEST_ID.fullmatch(received) else uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        _logger.exception("request_failed")
        response = JSONResponse(
            {"detail": "Erro interno do servidor.", "request_id": request_id},
            status_code=500,
        )
    response.headers[REQUEST_ID_HEADER] = request_id
    if not request.url.path.startswith(_PROBES):
        _logger.info(
            "request_handled",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=round((time.perf_counter() - start) * 1000, 1),
        )
    return response


def _is_probe(scope: MutableMapping[str, Any]) -> bool:
    """Diz se a requisição é de uma sonda, que fica fora das métricas."""
    return str(scope["path"]).startswith(_PROBES)


def create_app(meter_provider: MeterProvider | None = None) -> FastAPI:
    """Cria a API: configura os registros e as métricas e monta as rotas.

    O servidor chama esta função ao iniciar (a fábrica da aplicação), e por
    isso os registros dele já saem no formato do projeto.

    Args:
        meter_provider: o provedor das métricas; sem ele, o da configuração,
            que só existe com o receptor das métricas.

    Returns:
        A aplicação, que carrega o modelo na inicialização.
    """
    settings = get_settings()
    configure_logging(settings.logging)
    provider = meter_provider or create_meter_provider(settings.telemetry)
    app = FastAPI(
        title="pet-adoption",
        description=(
            "Estima, na publicação de um anúncio de adoção, a probabilidade de "
            "o pet ser adotado em até 30 dias."
        ),
        version=__version__,
        lifespan=_lifespan,
        # só as métricas: os registros já têm o identificador da requisição, e
        # o projeto não guarda rastros
        telemetry={
            "meter_provider": provider,
            "metrics": provider is not None,
            "tracing": False,
            "logs": False,
            "exclude": _is_probe,
        },
    )
    app.state.meter_provider = provider
    app.include_router(router)
    app.include_router(health)
    app.middleware("http")(correlate)
    return app


def run(host: str, port: int, reload: bool) -> None:
    """Inicia o servidor da API, com os registros pela configuração do projeto.

    Args:
        host: o endereço em que o servidor atende.
        port: a porta.
        reload: reinicia o servidor quando o código muda, no desenvolvimento.
    """
    uvicorn.run(
        "pet_adoption.serving.api:create_app",
        factory=True,
        host=host,
        port=port,
        reload=reload,
        # a recarga observa só o código do pacote, e não a pasta de onde a API
        # roda, que tem o ambiente virtual, com milhares de arquivos
        reload_dirs=[str(Path(__file__).parents[1])] if reload else None,
        # sem a configuração própria dos registros do Uvicorn: os dele passam
        # pela do projeto, configurada pela fábrica
        log_config=None,
        # a linha de cada requisição vem do middleware, com o identificador
        access_log=False,
    )
