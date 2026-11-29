"""Cliente da API de predição: o contrato do anúncio, a predição e os erros.

A interface conhece a API só pelo que ela publica: os campos do anúncio vêm da
documentação OpenAPI (`/openapi.json`), e as predições, das rotas `/v1/predict`,
para um anúncio, e `/v1/predict/batch`, para um lote.
Cada erro vira uma exceção com uma mensagem para quem usa a página.
"""

__all__ = [
    "REQUEST_ID_HEADER",
    "Kind",
    "ListingField",
    "Prediction",
    "ApiError",
    "ApiUnavailableError",
    "ListingRejectedError",
    "ApiResponseError",
    "read_contract",
    "ApiClient",
    "connect",
]

import math
from dataclasses import dataclass
from typing import Any, Literal

import httpx2
import structlog

REQUEST_ID_HEADER = "X-Request-ID"

Kind = Literal["choice", "integer", "number", "text"]
# o tipo de cada campo que não é de categorias, pelo tipo do JSON Schema
_KINDS: dict[str, Kind] = {"string": "text", "integer": "integer", "number": "number"}

# o nome do módulo aparece no registro, como o do logger nos do pacote
_logger = structlog.get_logger(logger_name=__name__)


@dataclass(frozen=True)
class ListingField:
    """Um campo do anúncio, como o contrato da API o descreve.

    Attributes:
        name: o nome do campo no contrato.
        title: o título que a API dá a ele.
        kind: o tipo: uma categoria, um número inteiro, um número ou um texto.
        required: se o anúncio precisa dele.
        options: as categorias aceitas, num campo de categorias.
        minimum: o menor valor aceito, num campo numérico.
        maximum: o maior valor aceito, num campo numérico.
    """

    name: str
    title: str
    kind: Kind
    required: bool
    options: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None


@dataclass(frozen=True)
class Prediction:
    """A predição de um anúncio, a versão do modelo e o identificador da requisição."""

    probability: float
    model_version: str
    request_id: str


class ApiError(Exception):
    """Uma chamada à API que não deu certo, com a mensagem para quem usa a página."""


class ApiUnavailableError(ApiError):
    """A API não respondeu: está fora do ar ou passou do tempo limite."""


class ListingRejectedError(ApiError):
    """A API recusou o anúncio (o código 422), com o motivo de cada campo."""


class ApiResponseError(ApiError):
    """A API respondeu com um erro, como o 500 ou o 503."""


def read_contract(document: dict[str, Any]) -> list[ListingField]:
    """Lê os campos do anúncio na documentação OpenAPI da API.

    Os campos opcionais aparecem como uma alternativa com o `null`; o limite
    exclusivo de um número vira o maior inteiro abaixo dele.

    Args:
        document: a documentação OpenAPI, como a API a publica.

    Returns:
        Os campos do esquema `Listing`, na ordem do contrato.
    """
    schema = document["components"]["schemas"]["Listing"]
    fields = []
    for name, field in schema["properties"].items():
        # um opcional é um anyOf com o null: o tipo do campo é a outra opção
        (spec,) = [
            option
            for option in field.get("anyOf", [field])
            if option.get("type") != "null"
        ]
        maximum = spec.get("maximum")
        if "exclusiveMaximum" in spec:
            maximum = float(math.ceil(spec["exclusiveMaximum"]) - 1)
        kind: Kind = "choice" if "enum" in spec else _KINDS[spec["type"]]
        fields.append(
            ListingField(
                name=name,
                title=field["title"],
                kind=kind,
                required=name in schema["required"],
                options=tuple(spec.get("enum", ())),
                minimum=spec.get("minimum"),
                maximum=maximum,
            )
        )
    return fields


class ApiClient:
    """Cliente da API de predição, sobre uma conexão HTTP aberta.

    A conexão é reaproveitada entre as requisições, enquanto o cliente existir.
    """

    def __init__(self, http: httpx2.Client) -> None:
        """Guarda a conexão com a API.

        Args:
            http: o cliente HTTP, com o endereço da API e o tempo limite.
        """
        self._http = http

    def contract(self) -> list[ListingField]:
        """Pede à API o contrato do anúncio.

        Returns:
            Os campos do anúncio, na ordem do contrato.

        Raises:
            ApiError: se a API não responder ou responder com um erro.
        """
        response = self._send("GET", "/openapi.json")
        return read_contract(response.json())

    def predict(self, listing: dict[str, Any], request_id: str) -> Prediction:
        """Pede à API a probabilidade de adoção rápida de um anúncio.

        Args:
            listing: o anúncio, com os campos do contrato.
            request_id: o identificador da requisição, que a API registra.

        Returns:
            A probabilidade, a versão do modelo e o identificador da requisição,
            como a API o devolveu.

        Raises:
            ApiError: se a API não responder, recusar o anúncio ou responder
                com um erro.
        """
        response = self._send(
            "POST",
            "/v1/predict",
            json=listing,
            headers={REQUEST_ID_HEADER: request_id},
        )
        body = response.json()
        _logger.info(
            "score_computed",
            probability=body["probability"],
            model_version=body["model_version"],
        )
        return Prediction(
            body["probability"],
            body["model_version"],
            response.headers[REQUEST_ID_HEADER],
        )

    def predict_batch(
        self, listings: list[dict[str, Any]], request_id: str
    ) -> list[float]:
        """Pede à API a probabilidade de adoção rápida de cada anúncio, num lote.

        Args:
            listings: os anúncios, com os campos do contrato.
            request_id: o identificador da requisição, que a API registra.

        Returns:
            A probabilidade de cada anúncio, na ordem do lote.

        Raises:
            ApiError: se a API não responder, recusar um anúncio ou responder
                com um erro.
        """
        response = self._send(
            "POST",
            "/v1/predict/batch",
            json={"listings": listings},
            headers={REQUEST_ID_HEADER: request_id},
        )
        probabilities: list[float] = response.json()["probabilities"]
        _logger.info("batch_computed", listings=len(listings))
        return probabilities

    def _send(self, method: str, path: str, **options: Any) -> httpx2.Response:
        """Envia a requisição e traduz as falhas nas exceções da interface."""
        try:
            response = self._http.request(method, path, **options)
        except httpx2.TransportError as error:
            _logger.warning("api_call_failed", path=path, error=type(error).__name__)
            raise ApiUnavailableError(
                f"A API não respondeu em {self._http.base_url}. "
                "Ela está no ar? (`just serve`)"
            ) from error
        if response.is_success:
            return response
        _logger.warning("api_call_failed", path=path, status_code=response.status_code)
        if response.status_code == 422:
            # cada erro diz o campo (o anúncio inteiro, numa regra entre campos) e
            # o motivo; o Pydantic prefixa a mensagem das regras do contrato
            reasons = [
                f"- {'.'.join(map(str, error['loc'][1:])) or 'anúncio'}: "
                f"{error['msg'].removeprefix('Value error, ')}"
                for error in response.json()["detail"]
            ]
            raise ListingRejectedError(
                "A API recusou o anúncio:\n" + "\n".join(reasons)
            )
        raise ApiResponseError(
            f"A API respondeu com o erro {response.status_code}. Identificador da "
            f"requisição: `{response.headers.get(REQUEST_ID_HEADER)}`."
        )


def connect(url: str, timeout: float) -> ApiClient:
    """Abre a conexão com a API.

    Args:
        url: o endereço da API.
        timeout: os segundos de espera por uma resposta.

    Returns:
        O cliente da API.
    """
    return ApiClient(httpx2.Client(base_url=url, timeout=timeout))
