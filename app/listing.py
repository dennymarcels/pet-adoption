"""O anúncio de adoção: o texto, gerado de um modelo em Jinja, e as sugestões.

O texto fixo fica no modelo, em `configs/`, e não no código: quem cuida do
texto o muda sem mexer no Python. As sugestões de melhoria saem de variações do
anúncio, cada uma com uma mudança só, avaliadas pelo modelo da API.
"""

__all__ = [
    "Variation",
    "Suggestion",
    "load_template",
    "render_listing",
    "vary",
    "rank",
]

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jinja2

from ui_settings import SuggestionSettings

# o que fazer para chegar a cada variação de saúde
_HEALTH_ADVICE = {
    "vacinado": "Vacine o pet e informe no anúncio",
    "vermifugado": "Vermifugue o pet e informe no anúncio",
    "castrado": "Castre o pet e informe no anúncio",
}


@dataclass(frozen=True)
class Variation:
    """O anúncio com uma mudança só, e o que fazer para chegar a ela."""

    advice: str
    listing: dict[str, Any]


@dataclass(frozen=True)
class Suggestion:
    """Uma sugestão de melhoria e o ganho que o modelo estima para ela.

    Attributes:
        advice: o que fazer.
        gain: o ganho na chance de adoção rápida, em pontos percentuais.
    """

    advice: str
    gain: float


def load_template(path: Path) -> jinja2.Template:
    """Lê o modelo de texto do anúncio.

    Um marcador que não existe nos dados do anúncio é um erro na geração, e não
    um espaço vazio no texto. O texto não é uma página: sem o escape de HTML.

    Args:
        path: o arquivo do modelo.

    Returns:
        O modelo, pronto para gerar anúncios.
    """
    environment = jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False)
    return environment.from_string(path.read_text(encoding="utf-8"))


def render_listing(template: jinja2.Template, listing: dict[str, Any]) -> str:
    """Gera o texto do anúncio.

    Args:
        template: o modelo de texto.
        listing: o anúncio, com todos os campos do contrato; os ausentes, com
            `None`.

    Returns:
        O anúncio pronto para publicar.
    """
    return template.render(listing).strip()


def vary(listing: dict[str, Any], settings: SuggestionSettings) -> list[Variation]:
    """Cria as variações do anúncio nos atributos em que ele pode melhorar.

    Cada variação muda um atributo só: o nome ausente ganha o nome de exemplo;
    a taxa acima de zero cai pela fração da configuração (a taxa zero fica de
    fora: a base não tem nenhuma, e o modelo extrapolaria); a saúde que não é
    `Sim` passa a ser.

    Args:
        listing: o anúncio, com todos os campos do contrato.
        settings: os atributos, o nome de exemplo e a fração da taxa.

    Returns:
        As variações, na ordem dos atributos da configuração.
    """
    variations = []
    for attribute in settings.attributes:
        value = listing[attribute]
        if attribute == "nome" and not value:
            variations.append(
                Variation(
                    "Dê um nome ao pet", listing | {"nome": settings.example_name}
                )
            )
        elif attribute == "taxa_adocao" and value:
            fee = round(value * settings.fee_factor, 2)
            variations.append(
                Variation(
                    f"Reduza a taxa de adoção para R$ {fee:.2f}".replace(".", ","),
                    listing | {"taxa_adocao": fee},
                )
            )
        elif attribute in _HEALTH_ADVICE and value != "Sim":
            variations.append(
                Variation(_HEALTH_ADVICE[attribute], listing | {attribute: "Sim"})
            )
    return variations


def rank(
    variations: list[Variation],
    original: float,
    probabilities: list[float],
    min_gain: float,
) -> list[Suggestion]:
    """Ordena as sugestões pelo ganho de cada variação sobre o anúncio original.

    Args:
        variations: as variações do anúncio.
        original: a probabilidade do anúncio original.
        probabilities: a probabilidade de cada variação, na mesma ordem.
        min_gain: o ganho mínimo, em pontos percentuais.

    Returns:
        As sugestões com o ganho de pelo menos o mínimo, da maior para a menor.
    """
    suggestions = [
        Suggestion(variation.advice, (probability - original) * 100)
        for variation, probability in zip(variations, probabilities, strict=True)
    ]
    return sorted(
        (suggestion for suggestion in suggestions if suggestion.gain >= min_gain),
        key=lambda suggestion: suggestion.gain,
        reverse=True,
    )
