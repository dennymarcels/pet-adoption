"""Testes do token de identidade do Google para o servidor do MLflow."""

import os

import pytest
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import Request
from google.oauth2 import id_token

from pet_adoption.serving.identity import authenticate_registry

ADDRESS = "https://pet-adoption-mlflow-123.southamerica-east1.run.app"


def test_token_for_the_server_goes_to_the_mlflow_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audiences = []

    def fetch_id_token(request: Request, audience: str) -> str:
        audiences.append(audience)
        return "token-de-teste"

    monkeypatch.setattr(id_token, "fetch_id_token", fetch_id_token)
    # a variável volta ao estado anterior no fim do teste
    monkeypatch.setenv("MLFLOW_TRACKING_TOKEN", "")

    authenticate_registry(ADDRESS)

    assert audiences == [ADDRESS]
    assert os.environ["MLFLOW_TRACKING_TOKEN"] == "token-de-teste"


@pytest.mark.usefixtures("no_google_credentials")
def test_environment_without_credentials_is_an_error() -> None:
    with pytest.raises(DefaultCredentialsError):
        authenticate_registry(ADDRESS)
