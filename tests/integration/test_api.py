"""Testes da API de predição: o contrato, as rotas e o modelo do registro."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import structlog
from conftest import VALID_LISTING, ListingFactory
from fastapi.testclient import TestClient
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
from structlog.testing import capture_logs

from pet_adoption import __version__
from pet_adoption.config import ExperimentSettings, get_settings
from pet_adoption.data.extract import load_listings
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.models.persist import save_experiment, save_model
from pet_adoption.models.registry import log_evaluation
from pet_adoption.models.train import train
from pet_adoption.serving.api import REQUEST_ID_HEADER, create_app
from pet_adoption.serving.inference import InferenceModel, load_inference_model
from pet_adoption.serving.schemas import MAX_BATCH_SIZE

pytestmark = [pytest.mark.integration, pytest.mark.slow]

# os eventos capturados com o contexto da requisição, como os registros o mostram
CONTEXT = [structlog.contextvars.merge_contextvars]

# o anúncio válido, só com os campos do contrato de entrada
LISTING = {column: VALID_LISTING[column] for column in INPUT_COLUMNS}
OPTIONAL = ["nome", "vacinado", "vermifugado", "castrado", "taxa_adocao", "descricao"]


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
    assert response.json()["model_version"] == "1"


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
