"""Testes do anúncio gerado pelo modelo de texto."""

from pathlib import Path
from typing import Any

import jinja2
import pytest
from listing import load_template, render_listing
from ui_settings import get_settings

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
