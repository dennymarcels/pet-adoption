"""API de predição: o modelo em produção servido por HTTP, com o FastAPI.

O modelo é carregado uma vez, na inicialização, pela interface de inferência:
se ele não carrega, a API não sobe. Cada resposta diz a versão do modelo e a
do pacote que a calcularam.
"""

__all__ = ["create_app", "get_model", "to_frame", "predict", "predict_batch", "run"]

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, TypedDict

import numpy as np
import pandas as pd
import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Request

from pet_adoption import __version__
from pet_adoption.config import get_settings
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.logs import configure_logging
from pet_adoption.serving.inference import InferenceModel, load_inference_model
from pet_adoption.serving.schemas import (
    BatchPrediction,
    BatchRequest,
    Listing,
    Prediction,
)


class _State(TypedDict):
    """O estado da aplicação, entregue a cada requisição."""

    model: InferenceModel


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[_State]:
    """Carrega o modelo em produção antes de a API atender a primeira requisição."""
    settings = get_settings().mlflow
    yield {"model": load_inference_model(settings.tracking_uri, settings.model_name)}


def get_model(request: Request) -> InferenceModel:
    """Entrega às rotas o modelo carregado na inicialização."""
    model: InferenceModel = request.state.model
    return model


Model = Annotated[InferenceModel, Depends(get_model)]

router = APIRouter(prefix="/v1")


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


@router.post("/predict")
def predict(listing: Listing, model: Model) -> Prediction:
    """Estima a probabilidade de o pet do anúncio ser adotado em até 30 dias."""
    (probability,) = model.predict_proba(to_frame([listing]))
    return Prediction(
        probability=probability,
        model_version=model.version,
        package_version=__version__,
    )


@router.post("/predict/batch")
def predict_batch(batch: BatchRequest, model: Model) -> BatchPrediction:
    """Estima a probabilidade de adoção em até 30 dias de cada anúncio do lote."""
    probabilities = model.predict_proba(to_frame(batch.listings))
    return BatchPrediction(
        probabilities=probabilities.tolist(),
        model_version=model.version,
        package_version=__version__,
    )


def create_app() -> FastAPI:
    """Cria a API: configura os registros e monta as rotas.

    O servidor chama esta função ao iniciar (a fábrica da aplicação), e por
    isso os registros dele já saem no formato do projeto.

    Returns:
        A aplicação, que carrega o modelo na inicialização.
    """
    configure_logging(get_settings().logging)
    app = FastAPI(
        title="pet-adoption",
        description=(
            "Estima, na publicação de um anúncio de adoção, a probabilidade de "
            "o pet ser adotado em até 30 dias."
        ),
        version=__version__,
        lifespan=_lifespan,
    )
    app.include_router(router)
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
    )
