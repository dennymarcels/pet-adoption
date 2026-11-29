"""Testes do anúncio: o texto gerado pelo modelo e as sugestões de melhoria."""

from pathlib import Path
from typing import Any

import jinja2
import pytest
from listing import Variation, load_template, rank, render_listing, vary
from pydantic import ValidationError
from ui_settings import SuggestionSettings, get_settings

# o anúncio de exemplo da documentação da API, com todos os campos
LISTING: dict[str, Any] = {
    "tipo": "Cachorro",
    "raca": "Vira-lata",
    "cor": "Caramelo",
    "porte": "Medio",
    "sexo": "Macho",
    "idade_meses": 4,
    "nome": "Rex",
    "vacinado": "Sim",
    "vermifugado": "Sim",
    "castrado": None,
    "taxa_adocao": 50.0,
    "quantidade": 1,
    "descricao": "Filhote brincalhão, ideal para famílias com espaço para correr.",
}
OPTIONAL = ["nome", "vacinado", "vermifugado", "castrado", "taxa_adocao", "descricao"]


@pytest.fixture
def template() -> jinja2.Template:
    """O modelo de texto do projeto, o da configuração."""
    return load_template(get_settings().template)


def test_listing_has_the_data_and_the_description(template: jinja2.Template) -> None:
    assert render_listing(template, LISTING) == (
        "Rex procura um lar!\n"
        "\n"
        "Cachorro macho, Vira-lata, de cor caramelo e porte médio, com 4 meses. "
        "Vacinação em dia. Vermifugação em dia. Taxa de adoção: R$ 50,00.\n"
        "\n"
        "Filhote brincalhão, ideal para famílias com espaço para correr."
    )


def test_missing_optional_fields_leave_their_sentences_out(
    template: jinja2.Template,
) -> None:
    listing = LISTING | dict.fromkeys(OPTIONAL)

    assert render_listing(template, listing) == (
        "Procura-se um lar!\n"
        "\n"
        "Cachorro macho, Vira-lata, de cor caramelo e porte médio, com 4 meses."
    )


def test_litter_and_free_adoption_have_their_sentences(
    template: jinja2.Template,
) -> None:
    listing = LISTING | {"quantidade": 3, "taxa_adocao": 0.0, "sexo": "Femea"}

    text = render_listing(template, listing)

    assert "Cachorro fêmea" in text
    assert "São 3 filhotes da mesma ninhada." in text
    assert "Adoção sem taxa." in text


def test_unknown_marker_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "listing.j2"
    path.write_text("{{ nome }} tem {{ idade }} meses.", encoding="utf-8")

    with pytest.raises(jinja2.UndefinedError, match="idade"):
        render_listing(load_template(path), LISTING)


@pytest.fixture
def suggestion_settings() -> SuggestionSettings:
    """As sugestões da configuração do projeto."""
    return get_settings().suggestions


def test_listing_varies_only_where_it_can_improve(
    suggestion_settings: SuggestionSettings,
) -> None:
    listing = LISTING | {"nome": None, "taxa_adocao": 80.0, "vermifugado": "Nao"}

    variations = vary(listing, suggestion_settings)

    assert [variation.advice for variation in variations] == [
        "Dê um nome ao pet",
        "Reduza a taxa de adoção para R$ 40,00",
        "Vermifugue o pet e informe no anúncio",
        "Castre o pet e informe no anúncio",
    ]
    # cada variação muda um atributo só
    changes = [
        {key for key in listing if variation.listing[key] != listing[key]}
        for variation in variations
    ]
    assert changes == [{"nome"}, {"taxa_adocao"}, {"vermifugado"}, {"castrado"}]


@pytest.mark.parametrize("fee", [0.0, None])
def test_fee_without_value_has_no_variation(
    suggestion_settings: SuggestionSettings, fee: float | None
) -> None:
    variations = vary(LISTING | {"taxa_adocao": fee}, suggestion_settings)

    assert not [variation for variation in variations if "taxa" in variation.advice]


def test_suggestions_are_the_gains_above_the_minimum_in_order() -> None:
    variations = [Variation(advice, LISTING) for advice in ("nome", "taxa", "vacina")]

    suggestions = rank(variations, 0.30, [0.305, 0.42, 0.35], min_gain=1)

    assert [suggestion.advice for suggestion in suggestions] == ["taxa", "vacina"]
    assert [round(suggestion.gain, 1) for suggestion in suggestions] == [12.0, 5.0]


def test_description_cannot_be_a_suggestion() -> None:
    with pytest.raises(ValidationError, match="descricao"):
        SuggestionSettings(
            attributes=["descricao"], example_name="Amigo", fee_factor=0.5, min_gain=1
        )
