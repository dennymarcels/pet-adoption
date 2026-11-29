"""Gerador de Anúncios: a página para quem anuncia um pet para adoção.

A página só fala com a API de predição, por HTTP: monta o formulário com o
contrato da API, gera o anúncio pelo modelo de texto e mostra a chance de
adoção em até 30 dias, com uma orientação e, quando a chance é baixa, as
sugestões de melhoria. Inicie-a com `uv run just ui`.

O Streamlit executa este arquivo de cima a baixo a cada interação.
"""

from typing import Any
from uuid import uuid4

import streamlit as st
import structlog

from api_client import ApiClient, ApiError, ListingField, Prediction, connect
from listing import load_template, rank, render_listing, vary
from ui_settings import configure_logging, get_settings

# os rótulos dos campos, em português: apresentação, e não contrato; um campo
# novo no contrato aparece com o título que a API dá a ele
LABELS = {
    "tipo": "Espécie",
    "raca": "Raça",
    "cor": "Cor",
    "porte": "Porte",
    "sexo": "Sexo",
    "idade_meses": "Idade (meses)",
    "nome": "Nome",
    "vacinado": "Vacinado",
    "vermifugado": "Vermifugado",
    "castrado": "Castrado",
    "taxa_adocao": "Taxa de adoção (R$)",
    "quantidade": "Quantidade de animais",
    "descricao": "Conte um pouco sobre o pet",
}
# as categorias do contrato, como aparecem nas opções
DISPLAY = {"Medio": "Médio", "Femea": "Fêmea", "Nao": "Não"}
MISSING = "Não informado"


def show_option(option: str | None) -> str:
    """O texto de uma opção: a categoria com acento, ou o valor ausente."""
    return MISSING if option is None else DISPLAY.get(option, option)


def field_input(field: ListingField) -> Any:
    """Mostra o campo do formulário, pelo tipo que o contrato dá a ele.

    O nome do campo no contrato é a chave do widget.

    Returns:
        O valor preenchido; num campo opcional em branco, `None`.
    """
    label = LABELS.get(field.name, field.title)
    if field.kind == "choice":
        options = [*field.options] if field.required else [None, *field.options]
        return st.selectbox(label, options, format_func=show_option, key=field.name)
    # os limites vêm do contrato; em branco, um número opcional fica ausente
    placeholder = None if field.required else MISSING
    if field.kind == "integer":
        return st.number_input(
            label,
            min_value=None if field.minimum is None else int(field.minimum),
            max_value=None if field.maximum is None else int(field.maximum),
            value=int(field.minimum or 0) if field.required else None,
            step=1,
            placeholder=placeholder,
            key=field.name,
        )
    if field.kind == "number":
        return st.number_input(
            label,
            min_value=field.minimum,
            max_value=field.maximum,
            value=(field.minimum or 0.0) if field.required else None,
            step=1.0,
            placeholder=placeholder,
            key=field.name,
        )
    if field.name == "descricao":
        value = st.text_area(
            label, placeholder="Uma ou duas frases, como num cadastro", key=field.name
        )
    else:
        value = st.text_input(label, key=field.name)
    return value if field.required else value or None


settings = get_settings()
configure_logging(settings.logging)
template = load_template(settings.template)


@st.cache_resource
def open_api() -> ApiClient:
    """O cliente da API, criado uma vez por processo e reaproveitado."""
    return connect(settings.api_url, settings.timeout)


# as respostas da API ficam em cache pelo prazo da configuração: o mesmo pedido
# não chama a API de novo, e um modelo novo na API só aparece depois do prazo;
# um erro não fica em cache. O identificador da requisição não entra na chave
# do cache (o sublinhado no nome do argumento).
@st.cache_data(ttl=settings.cache_ttl, show_spinner=False)
def get_contract() -> list[ListingField]:
    """O contrato do anúncio, pedido à API."""
    return open_api().contract()


@st.cache_data(ttl=settings.cache_ttl, show_spinner=False)
def predict(listing: dict[str, Any], _request_id: str) -> Prediction:
    """A predição de um anúncio, pedida à API."""
    return open_api().predict(listing, _request_id)


@st.cache_data(ttl=settings.cache_ttl, show_spinner=False)
def predict_batch(listings: list[dict[str, Any]], _request_id: str) -> list[float]:
    """As predições de um lote de anúncios, pedidas à API."""
    return open_api().predict_batch(listings, _request_id)


st.title("Gerador de Anúncios")
st.write(
    "Preencha os dados do pet para receber o anúncio pronto e a chance de "
    "adoção em até 30 dias."
)

try:
    fields = get_contract()
except ApiError as error:
    # sem o contrato, não há formulário
    st.error(str(error))
    st.stop()

# o formulário só envia no botão: mudar um campo não chama a API
with st.form("listing"):
    listing = {field.name: field_input(field) for field in fields}
    submitted = st.form_submit_button("Gerar anúncio")
if not submitted:
    st.stop()

# um identificador por envio, nos registros da interface e nos da API
request_id = uuid4().hex
structlog.contextvars.clear_contextvars()
structlog.contextvars.bind_contextvars(request_id=request_id)
try:
    with st.spinner("Calculando a chance de adoção..."):
        prediction = predict(listing, request_id)
except ApiError as error:
    st.error(str(error))
    st.stop()

st.subheader("Seu anúncio")
st.code(render_listing(template, listing), language=None, wrap_lines=True)

st.metric("Chance de adoção em até 30 dias", f"{prediction.probability:.0%}")
if prediction.probability >= settings.threshold:
    st.success("Está ótimo! O anúncio tem boa chance de adoção rápida.")
else:
    st.warning(
        "Pode melhorar! A chance de adoção rápida está abaixo de "
        f"{settings.threshold:.0%}."
    )
st.caption(
    f"Estimativa do modelo na versão {prediction.model_version}. "
    f"Identificador da requisição: `{prediction.request_id}`."
)
if prediction.probability >= settings.threshold:
    st.stop()

st.subheader("Sugestões de melhoria")
variations = vary(listing, settings.suggestions)
suggestions = []
if variations:
    try:
        with st.spinner("Calculando as sugestões..."):
            # o original e as variações num lote só: uma requisição, o mesmo modelo
            original, *probabilities = predict_batch(
                [listing, *[variation.listing for variation in variations]],
                request_id,
            )
    except ApiError as error:
        st.error(str(error))
        st.stop()
    suggestions = rank(
        variations, original, probabilities, settings.suggestions.min_gain
    )
for suggestion in suggestions:
    gain = f"{suggestion.gain:.1f}".replace(".", ",")
    st.markdown(f"- {suggestion.advice}: **+{gain} p.p.**")
if not suggestions:
    st.write(
        "Nenhuma mudança nos dados que você controla aumenta a chance em pelo "
        f"menos {settings.suggestions.min_gain:g} p.p."
    )
st.caption(
    "O ganho, em pontos percentuais (p.p.), é uma estimativa do modelo, que "
    "aprendeu com anúncios anteriores: mostra o que ele associa à adoção rápida, "
    "e não uma garantia."
)
