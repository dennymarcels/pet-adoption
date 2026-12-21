"""Gera lotes sintéticos de anúncios de adoção: a chegada de dados novos.

O gerador simula o mundo lá fora, e não faz parte do pipeline: os anúncios
seguem as características da base do projeto (as distribuições, a relação dos
atributos com o alvo, os campos ausentes e os erros de cadastro), com
parâmetros de *drift* para simular mudanças ao longo do tempo. A mesma semente,
com os mesmos parâmetros, gera o mesmo lote; com a semente 2026 e os valores
padrão, ele gera a base do projeto.

Os modos de saída:
    full    todas as colunas, com o alvo: os anúncios cujo prazo de 30 dias venceu;
    batch   os anúncios na publicação, sem o alvo e sem os dias desde a publicação;
    labels  o `id_pet` e o alvo, que chegam 30 dias depois da publicação.

Um lote completo (o modo `full`) avisa o orquestrador de que chegou, pelo
evento `pet-adoption.batch.arrived`, com o endereço do lote, quando o servidor
do Prefect está configurado (`PREFECT_API_URL`): o gatilho da implantação roda o
fluxo de treino com esse lote.

Com a opção `--api-url`, o lote do modo `batch` não é gravado: o gerador faz o
papel da plataforma de adoção e publica os anúncios na API de predição, com o
`id_pet`, que registra as predições. Os anúncios que o contrato da API recusa
não são publicados, como numa plataforma que valida o formulário.

Exemplos:
    uv run scripts/generate_batch.py --seed 7 --first-id 23000 --n 500
    uv run scripts/generate_batch.py --seed 7 --first-id 23000 --n 500 \
        --mode batch --api-url http://127.0.0.1:8000
"""

__all__ = [
    "BATCH_ARRIVED",
    "Mode",
    "Publication",
    "generate",
    "select_columns",
    "announce",
    "publish",
    "app",
]

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, NamedTuple, cast

import httpx2
import numpy as np
import pandas as pd
import typer
from prefect.events import emit_event
from prefect.settings import PREFECT_API_URL
from pydantic import ValidationError

from pet_adoption.config import get_settings
from pet_adoption.serving.schemas import MAX_BATCH_SIZE, Listing

# o evento que o gatilho da implantação espera (prefect.yaml)
BATCH_ARRIVED = "pet-adoption.batch.arrived"

_BREEDS = {
    "Cachorro": ["Vira-lata", "Poodle", "Labrador", "Shih Tzu", "Pinscher"],
    "Gato": ["SRD", "Angora", "Persa", "Siames", "Maine Coon"],
}
_COLORS = ["Cinza", "Malhado", "Branco", "Preto", "Caramelo"]
_SIZES = ["Pequeno", "Medio", "Grande"]
_NAMES = ["Toby", "Bidu", "Rex", "Luna", "Nina", "Mel"]
_DESCRIPTIONS = [
    "Dócil.",
    "Filhote brincalhão, ideal para famílias com espaço para correr.",
    "Animal muito carinhoso, adora crianças e já está castrado e vacinado.",
    "Muito bravo.",
    "Resgatado das ruas, ainda em adaptação, mas muito dócil com outros animais.",
]
# o campo: a proporção de ausentes e a de "Sim" entre os informados
_HEALTH_FIELDS = {
    "vacinado": (0.206, 0.684),
    "vermifugado": (0.205, 0.624),
    "castrado": (0.213, 0.503),
}

# os coeficientes do modelo logístico que gera o alvo, calibrados na base original
_TARGET_COEFFICIENTS = {
    "intercept": 0.591,
    "size_medium": -0.591,
    "size_large": -1.114,
    "age_years": -0.212,
    "fee_hundreds": -0.928,
    "has_name": 0.747,
    "vaccinated_yes": 0.269,
    "no_description": 0.217,
}

# as proporções de erros de cadastro por anúncio, calibradas na base original
_DIRT_RATES = {
    "age_sentinel": 12 / 3000,
    "negative_age": 8 / 3000,
    "uppercase_size": 15 / 3000,
    "fee_typo": 8 / 3000,
    "quantity_999": 6 / 3000,
    "negative_days": 5 / 3000,
    "excessive_days": 5 / 3000,
}

_COLUMNS = [
    "id_pet",
    "tipo",
    "raca",
    "cor",
    "porte",
    "sexo",
    "idade_meses",
    "nome",
    "vacinado",
    "vermifugado",
    "castrado",
    "taxa_adocao",
    "quantidade",
    "descricao",
    "dias_desde_listagem",
    "adotado_rapido",
]


class Mode(StrEnum):
    """As colunas do lote: o que se sabe do anúncio em cada momento."""

    FULL = "full"
    BATCH = "batch"
    LABELS = "labels"


def generate(
    n: int,
    seed: int,
    first_id: int = 20000,
    cat_share: float = 0.452,
    size_weights: tuple[float, float, float] = (0.450, 0.338, 0.212),
    age_shift: float = 0.0,
    fee_scale: float = 80.0,
    health_missing_multiplier: float = 1.0,
    target_shift: float = 0.0,
    dirt_multiplier: float = 1.0,
    refused_share: float = 0.0,
) -> pd.DataFrame:
    """Gera anúncios completos, com o alvo e os erros de cadastro.

    Args:
        n: o número de anúncios.
        seed: a semente do gerador aleatório: a mesma semente gera o mesmo lote.
        first_id: o número do primeiro `id_pet` (P<first_id>, P<first_id + 1>...).
        cat_share: a proporção de gatos (*drift* da população).
        size_weights: as proporções dos portes pequeno, médio e grande.
        age_shift: os meses somados à idade, limitada de 1 a 180 (*drift* da
            população).
        fee_scale: a média da taxa de adoção (*drift* do preço).
        health_missing_multiplier: multiplica a proporção dos campos de saúde
            ausentes.
        target_shift: somado ao intercepto do modelo do alvo (*drift* de
            conceito: um valor positivo aumenta a adoção rápida).
        dirt_multiplier: multiplica as proporções dos erros de cadastro, que a
            limpeza do modelo conserta.
        refused_share: a proporção dos anúncios com um erro que o contrato dos
            dados recusa, uma espécie desconhecida: eles vão para a quarentena.

    Returns:
        Os anúncios, com as colunas da base do projeto.
    """
    rng = np.random.default_rng(seed)

    species = np.where(rng.random(n) < cat_share, "Gato", "Cachorro")
    breed = np.array([rng.choice(_BREEDS[str(kind)]) for kind in species])
    color = rng.choice(_COLORS, size=n)
    weights = np.asarray(size_weights, dtype=float)
    size = rng.choice(_SIZES, size=n, p=weights / weights.sum())
    sex = rng.choice(["Macho", "Femea"], size=n)
    age = np.clip(rng.integers(1, 144, size=n) + age_shift, 1, 180).round()

    has_name = rng.random(n) >= 0.149
    name = rng.choice(_NAMES, size=n).astype(object)
    name[~has_name] = None
    has_description = rng.random(n) >= 0.177
    description = rng.choice(_DESCRIPTIONS, size=n).astype(object)
    description[~has_description] = None

    health = {}
    for field, (missing_share, yes_share) in _HEALTH_FIELDS.items():
        value = np.where(rng.random(n) < yes_share, "Sim", "Nao").astype(object)
        value[rng.random(n) < missing_share * health_missing_multiplier] = None
        health[field] = value

    fee = np.clip(rng.exponential(fee_scale, size=n), 0.01, 400).round(2)

    quantity = np.ones(n, dtype=int)
    litter = (age <= 4) & (rng.random(n) < 0.55)
    quantity[litter] = rng.choice(
        [2, 3, 4], size=litter.sum(), p=[20 / 46, 15 / 46, 11 / 46]
    )

    days = rng.integers(0, 201, size=n).astype(float)

    coefficients = _TARGET_COEFFICIENTS
    logit = (
        coefficients["intercept"]
        + target_shift
        + coefficients["size_medium"] * (size == "Medio")
        + coefficients["size_large"] * (size == "Grande")
        + coefficients["age_years"] * age / 12
        + coefficients["fee_hundreds"] * fee / 100
        + coefficients["has_name"] * has_name
        + coefficients["vaccinated_yes"] * (health["vacinado"] == "Sim")
        + coefficients["no_description"] * ~has_description
    )
    adopted = rng.random(n) < 1 / (1 + np.exp(-logit.astype(float)))

    listings = pd.DataFrame(
        {
            "id_pet": [f"P{first_id + i}" for i in range(n)],
            "tipo": species,
            "raca": breed,
            "cor": color,
            "porte": size,
            "sexo": sex,
            "idade_meses": age.astype(float),
            "nome": name,
            **health,
            "taxa_adocao": fee,
            "quantidade": quantity,
            "descricao": description,
            "dias_desde_listagem": days,
            "adotado_rapido": np.where(adopted, "Sim", "Nao"),
        }
    )

    # a taxa ausente e os erros de cadastro vêm depois do alvo: o alvo reflete
    # o animal, e os erros, o cadastro
    listings.loc[rng.random(n) < 0.013, "taxa_adocao"] = np.nan
    _inject_errors(listings, rng, dirt_multiplier)
    # o sorteio dos erros recusados vem por último: sem eles, a mesma semente
    # gera os mesmos anúncios de antes
    if refused_share:
        listings.loc[rng.random(n) < refused_share, "tipo"] = "Papagaio"
    return listings[_COLUMNS]


def _inject_errors(
    listings: pd.DataFrame, rng: np.random.Generator, multiplier: float
) -> None:
    """Injeta nos anúncios os erros de cadastro conhecidos da base do projeto."""
    n = len(listings)

    def draw(kind: str) -> np.ndarray:
        return rng.random(n) < _DIRT_RATES[kind] * multiplier

    listings.loc[draw("age_sentinel"), "idade_meses"] = 999.0
    negative = draw("negative_age")
    listings.loc[negative, "idade_meses"] = -rng.integers(
        1, 10, size=negative.sum()
    ).astype(float)
    uppercase = draw("uppercase_size")
    listings.loc[uppercase, "porte"] = listings.loc[uppercase, "porte"].str.upper()
    typo = draw("fee_typo")
    listings.loc[typo, "taxa_adocao"] = rng.choice(
        [5000.0, 12000.0, 99999.0], size=typo.sum(), p=[0.125, 0.5, 0.375]
    )
    listings.loc[draw("quantity_999"), "quantidade"] = 999
    negative_days = draw("negative_days")
    listings.loc[negative_days, "dias_desde_listagem"] = -rng.integers(
        1, 6, size=negative_days.sum()
    ).astype(float)
    excessive_days = draw("excessive_days")
    listings.loc[excessive_days, "dias_desde_listagem"] = rng.choice(
        [500.0, 800.0], size=excessive_days.sum()
    )


def select_columns(listings: pd.DataFrame, mode: Mode) -> pd.DataFrame:
    """Deixa só as colunas que se conhecem no momento do modo.

    Args:
        listings: os anúncios completos, como os devolve `generate`.
        mode: o momento: o prazo vencido, a publicação ou a chegada dos rótulos.

    Returns:
        Os anúncios, só com as colunas do modo.
    """
    if mode is Mode.BATCH:
        return listings.drop(columns=["adotado_rapido", "dias_desde_listagem"])
    if mode is Mode.LABELS:
        return listings[["id_pet", "adotado_rapido"]]
    return listings


def announce(source: str) -> bool:
    """Avisa o orquestrador de que um lote chegou, se ele estiver configurado.

    Args:
        source: o endereço do lote, local ou na nuvem.

    Returns:
        Se o evento foi enviado: sem o servidor do Prefect configurado, não há
        a quem avisar.
    """
    if not PREFECT_API_URL.value():
        return False
    emit_event(
        event=BATCH_ARRIVED,
        resource={"prefect.resource.id": f"pet-adoption.batch.{Path(source).stem}"},
        payload={"source": source},
    )
    return True


class Publication(NamedTuple):
    """O resultado da publicação de um lote na API de predição."""

    published: int
    refused: int
    requests: int


def publish(listings: pd.DataFrame, client: httpx2.Client) -> Publication:
    """Publica os anúncios na API de predição, com o `id_pet`, em lotes.

    Cada requisição leva até o tamanho máximo do lote da API. Os anúncios que o
    contrato recusa ficam de fora, como numa plataforma que valida o formulário
    antes de publicar.

    Args:
        listings: os anúncios na publicação, com o `id_pet` (o modo `batch`).
        client: o cliente HTTP, com o endereço da API.

    Returns:
        Os anúncios publicados, os recusados e as requisições feitas.

    Raises:
        httpx2.HTTPStatusError: se a API responder com um erro.
    """
    rows = cast(
        list[dict[str, Any]],
        listings.astype(object).where(listings.notna(), None).to_dict("records"),
    )
    valid: list[tuple[str, dict[str, Any]]] = []
    for row in rows:
        id_pet = str(row.pop("id_pet"))
        try:
            listing = Listing.model_validate(row)
        except ValidationError:
            continue
        valid.append((id_pet, listing.model_dump(mode="json")))
    requests = 0
    for start in range(0, len(valid), MAX_BATCH_SIZE):
        chunk = valid[start : start + MAX_BATCH_SIZE]
        response = client.post(
            "/v1/predict/batch",
            json={
                "listings": [listing for _, listing in chunk],
                "id_pets": [id_pet for id_pet, _ in chunk],
            },
        )
        response.raise_for_status()
        requests += 1
    return Publication(len(valid), len(rows) - len(valid), requests)


app = typer.Typer(help=__doc__.splitlines()[0] if __doc__ else None)


@app.command()
def main(
    seed: Annotated[int, typer.Option(help="A semente do gerador aleatório.")],
    n: Annotated[int, typer.Option(min=1, help="O número de anúncios.")] = 3000,
    first_id: Annotated[
        int, typer.Option(min=0, help="O número do primeiro id_pet.")
    ] = 20000,
    mode: Annotated[Mode, typer.Option(help="As colunas do lote.")] = Mode.FULL,
    output: Annotated[
        str | None,
        typer.Option(
            help=(
                "O arquivo do lote, local ou na nuvem (gs://...); sem ele, "
                "batch_<first-id>.csv na zona de chegada da configuração."
            )
        ),
    ] = None,
    cat_share: Annotated[float, typer.Option(min=0, max=1)] = 0.452,
    size_weights: Annotated[
        tuple[float, float, float],
        typer.Option(help="As proporções dos portes pequeno, médio e grande."),
    ] = (0.450, 0.338, 0.212),
    age_shift: float = 0.0,
    fee_scale: Annotated[float, typer.Option(min=0)] = 80.0,
    health_missing_multiplier: Annotated[float, typer.Option(min=0)] = 1.0,
    target_shift: float = 0.0,
    dirt_multiplier: Annotated[float, typer.Option(min=0)] = 1.0,
    refused_share: Annotated[
        float,
        typer.Option(
            min=0, max=1, help="A proporção de anúncios que o contrato recusa."
        ),
    ] = 0.0,
    api_url: Annotated[
        str | None,
        typer.Option(
            help=(
                "O endereço da API de predição: o lote do modo batch é publicado "
                "nela, e não gravado."
            )
        ),
    ] = None,
) -> None:
    """Gera um lote de anúncios e o grava na zona de chegada, ou o publica na API."""
    if api_url and mode is not Mode.BATCH:
        raise typer.BadParameter(
            "só o lote da publicação, --mode batch, vai para a API",
            param_hint="'--api-url'",
        )
    listings = generate(
        n=n,
        seed=seed,
        first_id=first_id,
        cat_share=cat_share,
        size_weights=size_weights,
        age_shift=age_shift,
        fee_scale=fee_scale,
        health_missing_multiplier=health_missing_multiplier,
        target_shift=target_shift,
        dirt_multiplier=dirt_multiplier,
        refused_share=refused_share,
    )
    if api_url:
        with httpx2.Client(base_url=api_url, timeout=30) as client:
            result = publish(select_columns(listings, mode), client)
        typer.echo(
            f"Anúncios publicados em {api_url}: {result.published}, em "
            f"{result.requests} requisições. Recusados pelo contrato da API: "
            f"{result.refused}."
        )
        return
    if output is None:
        incoming = get_settings().paths.incoming.rstrip("/")
        output = f"{incoming}/batch_{first_id}.csv"
    if "://" not in output:
        # uma pasta local que ainda não existe: na nuvem, as pastas não existem
        Path(output).parent.mkdir(parents=True, exist_ok=True)
    select_columns(listings, mode).to_csv(output, index=False)
    typer.echo(f"{len(listings)} anúncios gravados em {output}.")
    # só o lote completo, com o alvo, serve ao treino
    if mode is Mode.FULL and announce(output):
        typer.echo(f"Evento {BATCH_ARRIVED} enviado ao Prefect.")


if __name__ == "__main__":
    app()
