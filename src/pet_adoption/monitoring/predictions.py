"""O registro das predições: cada predição de um anúncio publicado, num banco.

A API grava, antes de responder, o anúncio, a probabilidade, a decisão, as
versões e o momento de cada predição que chega com o identificador do anúncio
(`id_pet`); o monitoramento as lê depois, por janela, e as junta aos rótulos
pelo identificador. As predições sem o identificador, como as simulações do
Gerador de Anúncios, não entram. A tabela é descrita pelo SQLAlchemy, que fala
com o Postgres, na produção e no Docker Compose, e com o SQLite, nos testes.
"""

__all__ = ["PREDICTIONS", "PredictionLog", "create_prediction_log"]

from collections.abc import Sequence
from datetime import UTC, datetime
from math import ceil
from typing import Any, cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Engine,
    Float,
    Identity,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    insert,
    make_url,
    select,
)

from pet_adoption import __version__
from pet_adoption.config import PredictionsSettings

_METADATA = MetaData()

# a tabela das predições, com as colunas na língua dos dados: o identificador,
# o anúncio como a API o recebeu, o que o modelo previu e quem previu, e quando
PREDICTIONS = Table(
    "predicoes",
    _METADATA,
    Column("id", Integer, Identity(), primary_key=True),
    Column("id_pet", String(64), nullable=False, index=True),
    Column("tipo", Text, nullable=False),
    Column("raca", Text, nullable=False),
    Column("cor", Text, nullable=False),
    Column("porte", Text, nullable=False),
    Column("sexo", Text, nullable=False),
    Column("idade_meses", Float, nullable=False),
    Column("nome", Text),
    Column("vacinado", Text),
    Column("vermifugado", Text),
    Column("castrado", Text),
    Column("taxa_adocao", Float),
    Column("quantidade", Integer, nullable=False),
    Column("descricao", Text),
    Column("probabilidade", Float, nullable=False),
    Column("previsao", Boolean, nullable=False),
    Column("versao_modelo", String(32), nullable=False),
    Column("versao_pacote", String(32), nullable=False),
    Column("previsto_em", DateTime(timezone=True), nullable=False, index=True),
)


class PredictionLog:
    """O banco das predições: a gravação, pela API, e a leitura, pelo monitoramento."""

    def __init__(self, engine: Engine) -> None:
        """Guarda a conexão com o banco, aberta só na primeira gravação ou leitura.

        Args:
            engine: o banco, pelo SQLAlchemy.
        """
        self._engine = engine

    def create_table(self) -> None:
        """Cria a tabela das predições, se ela ainda não existe."""
        _METADATA.create_all(self._engine)

    def record(
        self,
        id_pets: Sequence[str],
        listings: pd.DataFrame,
        probabilities: NDArray[np.float64],
        predictions: Sequence[bool],
        model_version: str,
    ) -> None:
        """Grava as predições de uma requisição, todas numa transação.

        Args:
            id_pets: o identificador de cada anúncio.
            listings: os anúncios, como o modelo os recebeu, na mesma ordem.
            probabilities: a probabilidade prevista de cada anúncio.
            predictions: a decisão de cada anúncio.
            model_version: a versão do modelo que previu.
        """
        moment = datetime.now(UTC)
        # o banco recebe None, e não o NaN do pandas, nos campos ausentes
        fields = cast(
            list[dict[str, Any]],
            listings.astype(object).where(listings.notna(), None).to_dict("records"),
        )
        rows: list[dict[str, Any]] = [
            {"id_pet": id_pet}
            | listing
            | {
                "probabilidade": float(probability),
                "previsao": bool(prediction),
                "versao_modelo": model_version,
                "versao_pacote": __version__,
                "previsto_em": moment,
            }
            for id_pet, listing, probability, prediction in zip(
                id_pets,
                fields,
                probabilities,
                predictions,
                strict=True,
            )
        ]
        with self._engine.begin() as connection:
            connection.execute(insert(PREDICTIONS), rows)

    def read(self, start: datetime, end: datetime) -> pd.DataFrame:
        """Lê as predições feitas numa janela, na ordem em que foram gravadas.

        Args:
            start: o começo da janela, incluído.
            end: o fim da janela, excluído.

        Returns:
            As predições, com as colunas da tabela.
        """
        query = (
            select(PREDICTIONS)
            .where(PREDICTIONS.c.previsto_em >= start, PREDICTIONS.c.previsto_em < end)
            .order_by(PREDICTIONS.c.id)
        )
        with self._engine.connect() as connection:
            return pd.read_sql(query, connection)

    def find(self, id_pets: Sequence[str]) -> pd.DataFrame:
        """Lê as predições dos anúncios dados, na ordem em que foram gravadas.

        Args:
            id_pets: os identificadores dos anúncios.

        Returns:
            As predições, com as colunas da tabela.
        """
        query = (
            select(PREDICTIONS)
            .where(PREDICTIONS.c.id_pet.in_(list(id_pets)))
            .order_by(PREDICTIONS.c.id)
        )
        with self._engine.connect() as connection:
            return pd.read_sql(query, connection)

    def dispose(self) -> None:
        """Fecha as conexões abertas com o banco."""
        self._engine.dispose()


def create_prediction_log(settings: PredictionsSettings) -> PredictionLog | None:
    """Cria o registro das predições no banco da configuração.

    No Postgres, o tempo limite vale para a conexão e para cada comando: o
    banco fora do ar ou lento não segura a requisição por mais que isso.

    Args:
        settings: o endereço do banco e o tempo limite.

    Returns:
        O registro, ou `None` se a configuração não tem o banco.
    """
    if settings.database_url is None:
        return None
    url = make_url(settings.database_url.get_secret_value())
    connect_args: dict[str, Any] = (
        {
            # o libpq conta a conexão em segundos inteiros, e o comando, em ms
            "connect_timeout": max(ceil(settings.timeout), 1),
            "options": f"-c statement_timeout={int(settings.timeout * 1000)}",
        }
        if url.get_backend_name() == "postgresql"
        else {"timeout": settings.timeout}
    )
    # a conexão guardada é conferida antes do uso: o banco que reiniciou não
    # derruba a primeira gravação depois dele
    engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
    return PredictionLog(engine)
