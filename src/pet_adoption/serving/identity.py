"""Identidade do Google para chamar o servidor do MLflow no Cloud Run.

No Cloud Run, o servidor do MLflow só aceita quem tem o papel de invocador e se
apresenta com um token de identidade do Google. O token vem das credenciais do
ambiente: no Cloud Run, as da conta de serviço do serviço, pelo servidor de
metadados; nesta máquina, não há nenhuma, e o servidor local não pede token.
"""

__all__ = ["authenticate_registry"]

import os

import structlog
from google.auth.transport.requests import Request
from google.oauth2 import id_token

_logger = structlog.get_logger(__name__)


def authenticate_registry(tracking_uri: str) -> None:
    """Entrega ao cliente do MLflow um token de identidade para o servidor.

    O token vale para o endereço do servidor e por 1 hora; ele vai para a
    variável `MLFLOW_TRACKING_TOKEN`, que o cliente envia em cada requisição.
    Chame antes de carregar o modelo, que só usa o registro na inicialização.

    Args:
        tracking_uri: o endereço do servidor do MLflow no Cloud Run.

    Raises:
        google.auth.exceptions.DefaultCredentialsError: se o ambiente não tiver
            credenciais do Google, como fora do Google Cloud.
    """
    os.environ["MLFLOW_TRACKING_TOKEN"] = id_token.fetch_id_token(
        Request(), tracking_uri
    )
    _logger.info("registry_authenticated", tracking_uri=tracking_uri)
