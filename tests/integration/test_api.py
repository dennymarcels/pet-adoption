"""Testes da API de predição: o contrato, as rotas e o modelo do registro."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import structlog
from conftest import VALID_LISTING, points
from fastapi.testclient import TestClient
from mlflow.exceptions import MlflowException
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from structlog.testing import capture_logs

from pet_adoption import __version__
from pet_adoption.config import get_settings
from pet_adoption.data.extract import load_listings
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.serving.api import REQUEST_ID_HEADER, create_app, decide
from pet_adoption.serving.inference import InferenceModel
from pet_adoption.serving.schemas import MAX_BATCH_SIZE

pytestmark = [pytest.mark.integration, pytest.mark.slow]

# os eventos capturados com o contexto da requisição, como os registros o mostram
CONTEXT = [structlog.contextvars.merge_contextvars]

# o anúncio válido, só com os campos do contrato de entrada
LISTING = {column: VALID_LISTING[column] for column in INPUT_COLUMNS}
OPTIONAL = ["nome", "vacinado", "vermifugado", "castrado", "taxa_adocao", "descricao"]


@pytest.mark.parametrize(
    "listing",
    [
        LISTING,
        LISTING | dict.fromkeys(OPTIONAL),
        {column: LISTING[column] for column in INPUT_COLUMNS if column not in OPTIONAL},
    ],
    ids=["complete", "optional-null", "optional-absent"],
)
def test_prediction_is_the_one_of_the_listing_read_from_a_csv(
    client: TestClient,
    champion: InferenceModel,
    listing: dict[str, Any],
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "listing.csv"
    pd.DataFrame([listing]).reindex(columns=INPUT_COLUMNS).to_csv(csv_path, index=False)
    (expected,) = champion.predict_proba(load_listings(csv_path))

    response = client.post("/v1/predict", json=listing)

    assert response.status_code == 200
    assert response.json() == {
        "probability": expected,
        "prediction": expected >= get_settings().serving.threshold,
        "model_version": "1",
        "package_version": __version__,
    }


def test_batch_returns_the_probabilities_in_the_order_of_the_listings(
    client: TestClient, champion: InferenceModel
) -> None:
    listings = [LISTING | {"porte": "Pequeno"}, LISTING | {"porte": "Grande"}]

    response = client.post("/v1/predict/batch", json={"listings": listings})

    assert response.status_code == 200
    expected = champion.predict_proba(pd.DataFrame(listings))
    assert response.json()["probabilities"] == expected.tolist()
    threshold = get_settings().serving.threshold
    assert response.json()["predictions"] == (expected >= threshold).tolist()
    assert response.json()["model_version"] == "1"


@pytest.mark.parametrize(
    ("probability", "expected"), [(0.49, False), (0.5, True), (0.9, True)]
)
def test_adoption_is_predicted_from_the_threshold(
    probability: float, expected: bool
) -> None:
    assert decide(np.array([probability])) == [expected]


@pytest.mark.parametrize(
    ("change", "location"),
    [
        ({"tipo": "Papagaio"}, ["body", "tipo"]),
        ({"sexo": "F"}, ["body", "sexo"]),
        ({"porte": "MEDIO"}, ["body", "porte"]),
        ({"vacinado": "sim"}, ["body", "vacinado"]),
        ({"idade_meses": -1}, ["body", "idade_meses"]),
        ({"idade_meses": 999}, ["body", "idade_meses"]),
        ({"quantidade": 0}, ["body", "quantidade"]),
        ({"quantidade": 11}, ["body", "quantidade"]),
        ({"taxa_adocao": -5}, ["body", "taxa_adocao"]),
        ({"taxa_adocao": 1500}, ["body", "taxa_adocao"]),
        ({"quantidade": 3, "idade_meses": 24}, ["body"]),
        ({"dias_desde_listagem": 10}, ["body", "dias_desde_listagem"]),
        ({"raca": ""}, ["body", "raca"]),
        ({"cor": "   "}, ["body", "cor"]),
    ],
)
def test_listing_outside_the_domain_is_rejected(
    client: TestClient, change: dict[str, Any], location: list[str]
) -> None:
    response = client.post("/v1/predict", json=LISTING | change)

    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [location]


def test_listing_without_a_required_field_is_rejected(client: TestClient) -> None:
    listing = {column: value for column, value in LISTING.items() if column != "tipo"}

    response = client.post("/v1/predict", json=listing)

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert (error["type"], error["loc"]) == ("missing", ["body", "tipo"])


@pytest.mark.parametrize("size", [0, MAX_BATCH_SIZE + 1])
def test_batch_outside_the_limits_is_rejected(client: TestClient, size: int) -> None:
    response = client.post("/v1/predict/batch", json={"listings": [LISTING] * size})

    assert response.status_code == 422


@pytest.mark.usefixtures("registered")
def test_api_does_not_start_without_the_champion() -> None:
    with pytest.raises(MlflowException, match="champion"), TestClient(create_app()):
        pass


def test_documentation_describes_the_routes_and_the_example(
    client: TestClient,
) -> None:
    document = client.get("/openapi.json").json()

    assert document["info"]["version"] == __version__
    assert {"/v1/predict", "/v1/predict/batch"} <= document["paths"].keys()
    (example,) = document["components"]["schemas"]["Listing"]["examples"]
    assert example["porte"] == "Medio"


def test_liveness_answers_without_looking_at_the_model(client: TestClient) -> None:
    response = client.get("/health/live")

    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_readiness_answers_with_the_loaded_model(client: TestClient) -> None:
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "model_version": "1"}


@pytest.mark.usefixtures("mlflow_uri")
def test_readiness_fails_without_the_model() -> None:
    # sem o `with`, a inicialização não roda, e o modelo não é carregado
    client = TestClient(create_app())

    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 503


def test_probes_are_out_of_the_documentation(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    assert not [path for path in paths if path.startswith("/health")]


def test_request_receives_a_new_identifier(client: TestClient) -> None:
    first = client.get("/health/live").headers[REQUEST_ID_HEADER]
    second = client.get("/health/live").headers[REQUEST_ID_HEADER]

    assert len(first) == 32
    assert first != second


def test_identifier_sent_by_the_client_is_kept(client: TestClient) -> None:
    response = client.get("/health/live", headers={REQUEST_ID_HEADER: "pedido-42"})

    assert response.headers[REQUEST_ID_HEADER] == "pedido-42"


@pytest.mark.parametrize(
    "received",
    ["x" * 65, "pedido 42", "pedido\x1b[31m42"],
    ids=["long", "space", "escape"],
)
def test_invalid_identifier_is_replaced(client: TestClient, received: str) -> None:
    response = client.get("/health/live", headers={REQUEST_ID_HEADER: received})

    assert response.headers[REQUEST_ID_HEADER] != received
    assert len(response.headers[REQUEST_ID_HEADER]) == 32


def test_request_line_is_logged_with_the_identifier(client: TestClient) -> None:
    with capture_logs(CONTEXT) as logs:
        response = client.post(
            "/v1/predict", json=LISTING, headers={REQUEST_ID_HEADER: "pedido-42"}
        )

    (line,) = [log for log in logs if log["event"] == "request_handled"]
    assert line["request_id"] == "pedido-42"
    assert (line["method"], line["path"], line["status_code"]) == (
        "POST",
        "/v1/predict",
        response.status_code,
    )
    assert line["duration_ms"] > 0


def test_probes_are_not_logged(client: TestClient) -> None:
    with capture_logs() as logs:
        client.get("/health/live")
        client.get("/health/ready")

    assert logs == []


@pytest.fixture
def failing_client(champion: InferenceModel) -> Iterator[TestClient]:
    """A API com uma rota a mais, só do teste, que registra um evento e falha."""
    app = create_app()

    @app.get("/v1/failure")
    def failure() -> None:
        structlog.get_logger("test").info("before_the_failure")
        raise RuntimeError("falha de propósito")

    with TestClient(app) as client:
        yield client


def test_unhandled_exception_is_logged_once_and_answered_with_500(
    failing_client: TestClient,
) -> None:
    with capture_logs(CONTEXT) as logs:
        response = failing_client.get(
            "/v1/failure", headers={REQUEST_ID_HEADER: "pedido-42"}
        )

    assert response.status_code == 500
    assert response.json() == {
        "detail": "Erro interno do servidor.",
        "request_id": "pedido-42",
    }
    # o evento da rota síncrona, o erro com o traceback e a linha da requisição,
    # todos com o identificador
    assert [(log["event"], log["request_id"]) for log in logs] == [
        ("before_the_failure", "pedido-42"),
        ("request_failed", "pedido-42"),
        ("request_handled", "pedido-42"),
    ]
    assert logs[1]["exc_info"] is True


@pytest.fixture
def reader(champion: InferenceModel) -> InMemoryMetricReader:
    """O leitor em memória das métricas da API, no lugar do envio ao receptor."""
    return InMemoryMetricReader()


@pytest.fixture
def measured_client(reader: InMemoryMetricReader) -> Iterator[TestClient]:
    """A API no ar, com as métricas lidas pelo leitor em memória."""
    app = create_app(MeterProvider(metric_readers=[reader]))
    with TestClient(app) as client:
        yield client


def test_requests_are_measured_by_the_route_template(
    measured_client: TestClient, reader: InMemoryMetricReader
) -> None:
    measured_client.post("/v1/predict", json=LISTING)
    measured_client.post("/v1/predict", json=LISTING | {"tipo": "Papagaio"})
    measured_client.post("/v1/predict/batch", json={"listings": [LISTING] * 2})

    durations = {
        (
            point.attributes["http.route"],
            point.attributes["http.response.status_code"],
        ): point.count
        for point in points(reader, "http.server.request.duration")
    }
    assert durations == {
        ("/v1/predict", 200): 1,
        ("/v1/predict", 422): 1,
        ("/v1/predict/batch", 200): 1,
    }


def test_probes_are_not_measured(
    measured_client: TestClient, reader: InMemoryMetricReader
) -> None:
    measured_client.get("/health/live")
    measured_client.get("/health/ready")

    assert points(reader, "http.server.request.duration") == []


def test_predictions_of_a_batch_are_counted_one_by_one(
    measured_client: TestClient, reader: InMemoryMetricReader
) -> None:
    measured_client.post("/v1/predict", json=LISTING)
    measured_client.post("/v1/predict/batch", json={"listings": [LISTING] * 3})

    counted = sum(point.value for point in points(reader, "pet_adoption.predictions"))
    assert counted == 4
    assert {
        point.attributes["model.version"]
        for point in points(reader, "pet_adoption.predictions")
    } == {"1"}


def test_failure_is_measured_as_a_server_error(
    champion: InferenceModel, reader: InMemoryMetricReader
) -> None:
    app = create_app(MeterProvider(metric_readers=[reader]))

    @app.get("/v1/failure")
    def failure() -> None:
        raise RuntimeError("falha de propósito")

    with TestClient(app) as client:
        client.get("/v1/failure")

    (point,) = points(reader, "http.server.request.duration")
    assert point.attributes["http.response.status_code"] == 500
    assert point.attributes["error.type"] == "500"


def test_memory_of_the_api_process_is_measured(
    measured_client: TestClient, reader: InMemoryMetricReader
) -> None:
    (memory,) = points(reader, "process.memory.usage")

    assert memory.value > 0


@pytest.mark.usefixtures("champion")
def test_without_the_receiver_nothing_is_measured() -> None:
    assert create_app().state.meter_provider is None


@pytest.fixture
def database_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """O banco das predições na configuração: um SQLite na pasta do teste."""
    url = f"sqlite:///{tmp_path / 'predictions.db'}"
    monkeypatch.setenv("PET_ADOPTION_PREDICTIONS__DATABASE_URL", url)
    get_settings.cache_clear()
    return url


@pytest.fixture
def logging_client(
    champion: InferenceModel, database_url: str, reader: InMemoryMetricReader
) -> Iterator[TestClient]:
    """A API no ar, com o banco das predições e as métricas em memória."""
    with TestClient(create_app(MeterProvider(metric_readers=[reader]))) as client:
        yield client


def recorded(database_url: str) -> pd.DataFrame:
    """As predições gravadas no banco, na ordem."""
    return pd.read_sql("SELECT * FROM predicoes ORDER BY id", database_url)


def test_prediction_with_the_identifier_is_recorded(
    logging_client: TestClient, database_url: str
) -> None:
    response = logging_client.post(
        "/v1/predict", params={"id_pet": "P123"}, json=LISTING
    )

    (row,) = recorded(database_url).itertuples()
    assert row.id_pet == "P123"
    assert row.raca == LISTING["raca"]
    assert row.probabilidade == response.json()["probability"]
    assert bool(row.previsao) == response.json()["prediction"]
    assert row.versao_modelo == "1"


def test_prediction_without_the_identifier_is_not_recorded(
    logging_client: TestClient, database_url: str
) -> None:
    logging_client.post("/v1/predict", json=LISTING)
    logging_client.post("/v1/predict/batch", json={"listings": [LISTING] * 2})

    assert recorded(database_url).empty


def test_batch_with_the_identifiers_is_recorded_in_order(
    logging_client: TestClient, database_url: str
) -> None:
    listings = [LISTING | {"porte": "Pequeno"}, LISTING | {"porte": "Grande"}]

    response = logging_client.post(
        "/v1/predict/batch", json={"listings": listings, "id_pets": ["P1", "P2"]}
    )

    rows = recorded(database_url)
    assert rows["id_pet"].tolist() == ["P1", "P2"]
    assert rows["porte"].tolist() == ["Pequeno", "Grande"]
    assert rows["probabilidade"].tolist() == response.json()["probabilities"]


@pytest.mark.parametrize(
    "request_options",
    [
        {"url": "/v1/predict", "params": {"id_pet": "P1; DROP"}, "json": LISTING},
        {"url": "/v1/predict/batch", "json": {"listings": [LISTING], "id_pets": []}},
        {
            "url": "/v1/predict/batch",
            "json": {"listings": [LISTING], "id_pets": ["P1", "P2"]},
        },
    ],
    ids=["invalid-identifier", "no-identifiers", "more-identifiers"],
)
def test_wrong_identifiers_are_rejected(
    logging_client: TestClient, request_options: dict[str, Any]
) -> None:
    response = logging_client.post(**request_options)

    assert response.status_code == 422


def test_the_listing_contract_does_not_have_the_identifier(client: TestClient) -> None:
    schemas = client.get("/openapi.json").json()["components"]["schemas"]

    assert "id_pet" not in schemas["Listing"]["properties"]
    assert "id_pets" in schemas["BatchRequest"]["properties"]


@pytest.mark.usefixtures("champion")
def test_unavailable_database_does_not_stop_the_prediction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reader: InMemoryMetricReader
) -> None:
    # um banco numa pasta que não existe: a tabela não é criada, e cada gravação falha
    missing = tmp_path / "nao-existe" / "predictions.db"
    monkeypatch.setenv("PET_ADOPTION_PREDICTIONS__DATABASE_URL", f"sqlite:///{missing}")
    get_settings.cache_clear()

    # a aplicação configura os registros ao ser criada: a captura vem depois
    app = create_app(MeterProvider(metric_readers=[reader]))
    with capture_logs() as logs, TestClient(app) as client:
        single = client.post("/v1/predict", params={"id_pet": "P1"}, json=LISTING)
        batch = client.post(
            "/v1/predict/batch",
            json={"listings": [LISTING] * 2, "id_pets": ["P2", "P3"]},
        )

    assert (single.status_code, batch.status_code) == (200, 200)
    failures = [log for log in logs if log["log_level"] == "error"]
    assert [log["event"] for log in failures] == [
        "prediction_table_not_created",
        "predictions_not_recorded",
        "predictions_not_recorded",
    ]
    lost = sum(
        point.value for point in points(reader, "pet_adoption.predictions.unrecorded")
    )
    assert lost == 3
