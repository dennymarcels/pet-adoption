"""O anúncio de adoção, gerado de um modelo de texto em Jinja.

O texto fixo fica no modelo, em `configs/`, e não no código: quem cuida do
texto o muda sem mexer no Python.
"""

__all__ = ["load_template", "render_listing"]

from pathlib import Path
from typing import Any

import jinja2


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
