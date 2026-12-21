"""Contrato da API de predição: o anúncio recebido, o lote e as respostas.

O anúncio é validado na borda, antes do modelo, com as categorias e os limites
do domínio: quem chama a API sabe na hora o que errou. Os campos do anúncio são
as colunas do contrato de entrada do modelo, em português; o resto da API, em
inglês, como os nomes do código.
"""

__all__ = [
    "MAX_BATCH_SIZE",
    "PetId",
    "Listing",
    "BatchRequest",
    "Prediction",
    "BatchPrediction",
    "Liveness",
    "Readiness",
    "accepted_by_contract",
]

from typing import Annotated, Literal, Self

import pandas as pd
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from pet_adoption.data.domain import (
    AGE_SENTINEL,
    MAX_ADOPTION_FEE,
    MAX_LITTER_AGE_MONTHS,
    MAX_QUANTITY,
    Sex,
    Size,
    Species,
    YesNo,
)

MAX_BATCH_SIZE = 100  # anúncios por requisição: protege a memória e o tempo dela

# um texto obrigatório: sem os espaços das pontas, com ao menos 1 caractere
RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# o identificador do anúncio publicado, o id_pet da plataforma: curto, só com
# letras, números, hífen e sublinhado, porque vai para o banco das predições
PetId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class Listing(BaseModel):
    """O anúncio de adoção, como existe na publicação.

    Os campos opcionais podem faltar ou vir com `null`: o modelo os trata
    como ausentes.
    """

    # recusa um campo que o contrato não conhece; o exemplo, o anúncio da Seção 10
    # do notebook, vai para a documentação
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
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
                    "descricao": (
                        "Filhote brincalhão, ideal para famílias com espaço "
                        "para correr."
                    ),
                }
            ]
        },
    )

    tipo: Species
    raca: RequiredText
    cor: RequiredText
    porte: Size
    sexo: Sex
    idade_meses: float = Field(ge=0, lt=AGE_SENTINEL, description="A idade, em meses.")
    nome: str | None = None
    vacinado: YesNo | None = None
    vermifugado: YesNo | None = None
    castrado: YesNo | None = None
    taxa_adocao: float | None = Field(
        default=None, ge=0, le=MAX_ADOPTION_FEE, description="A taxa, em reais."
    )
    quantidade: int = Field(ge=1, le=MAX_QUANTITY, description="Os animais do anúncio.")
    descricao: str | None = None

    @model_validator(mode="after")
    def litter_of_puppies(self) -> Self:
        """Mais de um animal no anúncio só com filhotes, uma ninhada."""
        if self.quantidade > 1 and self.idade_meses > MAX_LITTER_AGE_MONTHS:
            raise ValueError(
                "mais de um animal no anúncio só com filhotes de até "
                f"{MAX_LITTER_AGE_MONTHS} meses"
            )
        return self


class BatchRequest(BaseModel):
    """Um lote de anúncios, previstos numa só requisição.

    Os identificadores, opcionais, são os dos anúncios publicados, na mesma
    ordem: com eles, as predições são registradas para o monitoramento.
    """

    model_config = ConfigDict(extra="forbid")

    listings: list[Listing] = Field(min_length=1, max_length=MAX_BATCH_SIZE)
    id_pets: list[PetId] | None = Field(
        default=None,
        description=(
            "O identificador de cada anúncio publicado, na ordem dos anúncios: "
            "com ele, as predições são registradas para o monitoramento."
        ),
    )

    @model_validator(mode="after")
    def one_id_per_listing(self) -> Self:
        """Os identificadores, quando vêm, são um por anúncio."""
        if self.id_pets is not None and len(self.id_pets) != len(self.listings):
            raise ValueError(
                f"{len(self.id_pets)} identificadores para "
                f"{len(self.listings)} anúncios: envie um por anúncio"
            )
        return self


class Prediction(BaseModel):
    """A predição de um anúncio, com o modelo e o código que a calcularam."""

    probability: float = Field(
        ge=0, le=1, description="A probabilidade de adoção em até 30 dias."
    )
    prediction: bool = Field(
        description="A adoção em até 30 dias: a probabilidade chega ao limiar."
    )
    model_version: str = Field(description="A versão do modelo no registro.")
    package_version: str = Field(description="A versão do pacote que respondeu.")


class BatchPrediction(BaseModel):
    """As predições de um lote, na ordem dos anúncios."""

    probabilities: list[float] = Field(
        description="A probabilidade de adoção em até 30 dias de cada anúncio."
    )
    predictions: list[bool] = Field(
        description="A adoção em até 30 dias de cada anúncio, pelo mesmo limiar."
    )
    model_version: str = Field(description="A versão do modelo no registro.")
    package_version: str = Field(description="A versão do pacote que respondeu.")


class Liveness(BaseModel):
    """A resposta da sonda de vida: o processo responde."""

    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    """A resposta da sonda de prontidão: o modelo está carregado."""

    status: Literal["ready"] = "ready"
    model_version: str = Field(description="A versão do modelo no registro.")


def accepted_by_contract(listings: pd.DataFrame) -> pd.Series:
    """Diz, para cada anúncio de uma tabela, se o contrato da API o aceita.

    Os campos ausentes valem como não preenchidos, e as colunas que não são do
    anúncio, como o `id_pet` e o alvo, são ignoradas.

    Args:
        listings: os anúncios, com os campos do contrato de entrada.

    Returns:
        Para cada anúncio, na mesma ordem e com o mesmo índice, se ele é aceito.
    """
    fields = [name for name in Listing.model_fields if name in listings.columns]
    rows = listings[fields].astype(object).where(listings[fields].notna(), None)
    accepted = []
    for row in rows.to_dict("records"):
        try:
            Listing.model_validate(row)
        except ValidationError:
            accepted.append(False)
        else:
            accepted.append(True)
    return pd.Series(accepted, index=listings.index, dtype=bool)
