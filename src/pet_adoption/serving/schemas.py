"""Contrato da API de predição: o anúncio recebido, o lote e as respostas.

O anúncio é validado na borda, antes do modelo, com as categorias e os limites
do domínio: quem chama a API sabe na hora o que errou. Os campos do anúncio são
as colunas do contrato de entrada do modelo, em português; o resto da API, em
inglês, como os nomes do código.
"""

__all__ = [
    "MAX_BATCH_SIZE",
    "Listing",
    "BatchRequest",
    "Prediction",
    "BatchPrediction",
    "Liveness",
    "Readiness",
]

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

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
                    "castrado": "Não",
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
    """Um lote de anúncios, previstos numa só requisição."""

    model_config = ConfigDict(extra="forbid")

    listings: list[Listing] = Field(min_length=1, max_length=MAX_BATCH_SIZE)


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
