"""Testes do cliente da API: o contrato, a predição e os erros."""

from typing import Any

import httpx2
import pytest
import structlog
from api_client import (
    REQUEST_ID_HEADER,
    ApiClient,
    ApiResponseError,
    ApiUnavailableError,
    ListingField,
    ListingRejectedError,
    Prediction,
    connect,
    read_contract,
)
from fastapi.testclient import TestClient
from structlog.testing import capture_logs
from test_listing import LISTING

# um esquema de exemplo, no formato que o FastAPI publica
DOCUMENT: dict[str, Any] = {
    "components": {
        "schemas": {
            "Listing": {
                "properties": {
                    "porte": {
                        "type": "string",
                        "enum": ["Pequeno", "Medio", "Grande"],
                        "title": "Porte",
                    },
                    "idade_meses": {
                        "type": "number",
                        "exclusiveMaximum": 999.0,
                        "minimum": 0.0,
                        "title": "Idade Meses",
                    },
                    "vacinado": {
                        "anyOf": [
                            {"type": "string", "enum": ["Sim", "Nao"]},
                            {"type": "null"},
                        ],
                        "title": "Vacinado",
                    },
                    "quantidade": {
                        "type": "integer",
                        "maximum": 10.0,
                        "minimum": 1.0,
                        "title": "Quantidade",
                    },
                    "nome": {
                        "anyOf": [{"type": "string"}, {"type": "null"}],
                        "title": "Nome",
                    },
                },
                "required": ["porte", "idade_meses", "quantidade"],
            }
        }
    }
}


def test_contract_reads_the_fields_of_the_schema() -> None:
    assert read_contract(DOCUMENT) == [
        ListingField(
            "porte", "Porte", "choice", True, options=("Pequeno", "Medio", "Grande")
        ),
        ListingField(
            "idade_meses", "Idade Meses", "number", True, minimum=0, maximum=998
        ),
        ListingField("vacinado", "Vacinado", "choice", False, options=("Sim", "Nao")),
        ListingField(
            "quantidade", "Quantidade", "integer", True, minimum=1, maximum=10
        ),
        ListingField("nome", "Nome", "text", False),
    ]


@pytest.mark.integration
@pytest.mark.slow
def test_contract_of_the_api_has_the_listing_fields(client: TestClient) -> None:
    fields = {field.name: field for field in ApiClient(client).contract()}

    assert list(fields) == list(LISTING)
    assert fields["porte"].options == ("Pequeno", "Medio", "Grande")
    assert (fields["idade_meses"].minimum, fields["idade_meses"].maximum) == (0, 998)
    assert (fields["taxa_adocao"].kind, fields["taxa_adocao"].required) == (
        "number",
        False,
    )
    assert fields["vacinado"].options == ("Sim", "Nao")
    assert fields["descricao"].kind == "text"


@pytest.mark.integration
@pytest.mark.slow
def test_prediction_is_the_one_of_the_api_with_the_identifier(
    client: TestClient,
) -> None:
    expected = client.post("/v1/predict", json=LISTING).json()

    with capture_logs([structlog.contextvars.merge_contextvars]) as logs:
        prediction = ApiClient(client).predict(LISTING, "pedido-42")

    assert prediction == Prediction(expected["probability"], "1", "pedido-42")
    (line,) = [log for log in logs if log["event"] == "request_handled"]
    assert line["request_id"] == "pedido-42"


@pytest.mark.integration
@pytest.mark.slow
def test_batch_has_the_probabilities_of_the_api_in_order(client: TestClient) -> None:
    listings = [LISTING | {"porte": "Pequeno"}, LISTING | {"porte": "Grande"}]
    expected = client.post("/v1/predict/batch", json={"listings": listings}).json()

    with capture_logs([structlog.contextvars.merge_contextvars]) as logs:
        probabilities = ApiClient(client).predict_batch(listings, "pedido-42")

    assert probabilities == expected["probabilities"]
    (line,) = [log for log in logs if log["event"] == "request_handled"]
    assert (line["path"], line["request_id"]) == ("/v1/predict/batch", "pedido-42")


def test_api_out_of_the_air_is_unavailable() -> None:
    api = connect("http://127.0.0.1:1", timeout=1)

    with pytest.raises(ApiUnavailableError, match="não respondeu em http://127"):
        api.predict(LISTING, "pedido-42")


@pytest.mark.integration
@pytest.mark.slow
def test_rejected_listing_has_the_reason_of_the_api(client: TestClient) -> None:
    listing = LISTING | {"quantidade": 3, "idade_meses": 24}

    with pytest.raises(ListingRejectedError, match="anúncio: mais de um animal"):
        ApiClient(client).predict(listing, "pedido-42")


@pytest.mark.parametrize("status_code", [500, 503])
def test_error_of_the_api_has_the_identifier(status_code: int) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            status_code,
            headers={REQUEST_ID_HEADER: request.headers[REQUEST_ID_HEADER]},
        )

    api = ApiClient(
        httpx2.Client(base_url="http://api", transport=httpx2.MockTransport(answer))
    )

    with pytest.raises(ApiResponseError, match=f"erro {status_code}.*pedido-42"):
        api.predict(LISTING, "pedido-42")
