"""Testes da página do Gerador de Anúncios, com o testador oficial do Streamlit.

A página chama a API de verdade, com o modelo do registro temporário: o cliente
da interface usa o cliente de testes da API, que é um cliente do `httpx2`.
"""

from collections.abc import Iterator, MutableMapping
from pathlib import Path
from typing import Any

import api_client
import pytest
import streamlit as st
import structlog
import ui_settings
from api_client import ApiClient, ApiResponseError
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Widget
from structlog.testing import capture_logs

pytestmark = [pytest.mark.integration, pytest.mark.slow]

PAGE = Path(__file__).parents[2] / "app" / "listing_generator.py"

# os registros capturados, um dicionário por evento
Logs = list[MutableMapping[str, Any]]

# o anúncio preenchido nos testes; os campos que faltam ficam como a página os
# mostra: as categorias na primeira opção, os números no mínimo, os opcionais
# em branco
FILLED = {
    "raca": "Vira-lata",
    "cor": "Caramelo",
    "idade_meses": 4.0,
    "nome": "Rex",
    "vacinado": "Sim",
}


@pytest.fixture(autouse=True)
def fresh_cache() -> Iterator[None]:
    """Limpa o cache da página, que vale para o processo, a cada teste."""
    st.cache_data.clear()
    st.cache_resource.clear()
    yield
    st.cache_data.clear()
    st.cache_resource.clear()


@pytest.fixture
def page(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    """A página aberta, com a API do teste no lugar da do servidor."""
    monkeypatch.setattr(api_client, "connect", lambda url, timeout: ApiClient(client))
    return AppTest.from_file(str(PAGE), default_timeout=30).run()


@pytest.fixture
def logs(monkeypatch: pytest.MonkeyPatch) -> Iterator[Logs]:
    """Os registros da interface e da API, capturados com o contexto."""
    # os registros capturados, e não os configurados pela página
    monkeypatch.setattr(ui_settings, "configure_logging", lambda settings: None)
    with capture_logs([structlog.contextvars.merge_contextvars]) as logs:
        yield logs


def requests_to(logs: Logs, path: str) -> Logs:
    """As linhas das requisições que a API atendeu num caminho."""
    return [
        log for log in logs if log["event"] == "request_handled" and log["path"] == path
    ]


def submit(page: AppTest, changes: dict[str, Any]) -> AppTest:
    """Preenche o formulário com as mudanças e o envia."""
    widgets = {node.key: node for node in page.main if isinstance(node, Widget)}
    for name, value in changes.items():
        widgets[name].set_value(value)
    page.button[0].click()
    return page.run()


def listing_of(changes: dict[str, Any]) -> dict[str, Any]:
    """O anúncio que a página manda à API com as mudanças."""
    return {
        "tipo": "Cachorro",
        "raca": "",
        "cor": "",
        "porte": "Pequeno",
        "sexo": "Femea",
        "idade_meses": 0.0,
        "nome": None,
        "vacinado": None,
        "vermifugado": None,
        "castrado": None,
        "taxa_adocao": None,
        "quantidade": 1,
        "descricao": None,
    } | changes


def test_form_has_the_fields_of_the_contract(page: AppTest) -> None:
    assert [box.key for box in page.selectbox] == [
        "tipo",
        "porte",
        "sexo",
        "vacinado",
        "vermifugado",
        "castrado",
    ]
    assert page.selectbox(key="porte").options == ["Pequeno", "Médio", "Grande"]
    assert page.selectbox(key="vacinado").options == ["Não informado", "Sim", "Não"]
    assert page.number_input(key="idade_meses").max == 998
    assert page.metric == []


# o modelo do teste aprendeu que o porte pequeno é adotado rápido, e o grande,
# sem a vacinação informada, não
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"porte": "Pequeno"}, "Está ótimo!"),
        ({"porte": "Grande", "vacinado": None}, "Pode melhorar!"),
    ],
    ids=["good", "weak"],
)
def test_score_is_the_one_of_the_api_with_the_message(
    page: AppTest, client: TestClient, change: dict[str, Any], message: str
) -> None:
    changes = FILLED | change
    expected = client.post("/v1/predict", json=listing_of(changes)).json()

    submit(page, changes)

    assert page.metric[0].value == f"{expected['probability']:.0%}"
    (alert,) = [node.value for node in page.success] + [
        node.value for node in page.warning
    ]
    assert alert.startswith(message)
    assert page.code[0].value.startswith("Rex procura um lar!")


def test_interface_and_api_log_the_same_identifier(page: AppTest, logs: Logs) -> None:
    submit(page, FILLED)

    (score,) = [log for log in logs if log["event"] == "score_computed"]
    (line,) = requests_to(logs, "/v1/predict")
    assert score["request_id"] == line["request_id"]
    assert score["request_id"] in page.caption[0].value


def test_litter_of_adults_is_rejected_by_the_api(page: AppTest) -> None:
    submit(page, FILLED | {"quantidade": 3, "idade_meses": 24.0})

    assert "mais de um animal" in page.error[0].value
    assert page.metric == []


def test_page_without_the_api_shows_the_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LISTING_GENERATOR_API_URL", "http://127.0.0.1:1")

    page = AppTest.from_file(str(PAGE), default_timeout=30).run()

    assert "A API não respondeu em http://127.0.0.1:1" in page.error[0].value
    assert page.selectbox == []


def test_weak_listing_has_the_suggestions_of_one_batch(
    page: AppTest, logs: Logs
) -> None:
    submit(page, FILLED | {"porte": "Grande", "vacinado": None, "nome": ""})

    suggestions = [node.value for node in page.markdown if node.value.startswith("-")]
    gains = [
        float(text.split("+")[1].split()[0].replace(",", ".")) for text in suggestions
    ]
    assert suggestions[0].startswith("- Vacine o pet")
    assert gains == sorted(gains, reverse=True)
    assert min(gains) >= 1
    # o original e as variações numa requisição só
    (batch,) = requests_to(logs, "/v1/predict/batch")
    assert batch["status_code"] == 200


def test_good_listing_has_no_suggestions(page: AppTest, logs: Logs) -> None:
    submit(page, FILLED | {"porte": "Pequeno"})

    assert page.success
    assert not [node for node in page.subheader if "Sugestões" in node.value]
    assert requests_to(logs, "/v1/predict/batch") == []


def test_same_listing_again_does_not_call_the_api(page: AppTest, logs: Logs) -> None:
    changes = FILLED | {"porte": "Grande", "vacinado": None}
    first = submit(page, changes).metric[0].value
    identifier = page.caption[0].value

    page.button[0].click()
    page.run()

    assert page.metric[0].value == first
    # a resposta do cache, com o identificador da requisição que a calculou
    assert page.caption[0].value == identifier
    # o contrato, pedido ao abrir a página, também veio do cache
    assert requests_to(logs, "/openapi.json") == []
    assert len(requests_to(logs, "/v1/predict")) == 1
    assert len(requests_to(logs, "/v1/predict/batch")) == 1


def test_weak_listing_without_enough_gain_has_no_suggestions(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LISTING_GENERATOR_SUGGESTIONS__MIN_GAIN", "100")
    monkeypatch.setattr(api_client, "connect", lambda url, timeout: ApiClient(client))
    page = AppTest.from_file(str(PAGE), default_timeout=30).run()

    submit(page, FILLED | {"porte": "Grande", "vacinado": None})

    assert any(node.value.startswith("Nenhuma mudança") for node in page.markdown)


def test_error_in_the_batch_is_shown(
    page: AppTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any) -> list[float]:
        raise ApiResponseError("A API respondeu com o erro 503.")

    monkeypatch.setattr(ApiClient, "predict_batch", fail)

    submit(page, FILLED | {"porte": "Grande", "vacinado": None})

    assert page.metric
    assert page.error[0].value == "A API respondeu com o erro 503."
