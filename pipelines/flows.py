"""O fluxo de treino: o pipeline do projeto, orquestrado pelo Prefect.

O fluxo só chama os comandos do projeto, a CLI do pacote e o DVC, sem lógica
própria: o grafo das etapas e o cache ficam no `dvc.yaml`, e cada etapa, num
comando do pacote. Cada tarefa roda um comando e leva a saída dele aos
registros da tarefa, na interface do Prefect.

Para rodar na sua máquina, com o servidor do Prefect e o do MLflow ligados:
    uv run just pipeline
"""

__all__ = [
    "CommandError",
    "run_command",
    "ingest",
    "train",
    "evaluate",
    "test_model",
    "promote",
    "summarize",
    "train_pipeline",
]

import os
import shlex
import subprocess
import sys

import pandas as pd
from prefect import flow, get_run_logger, task
from prefect.artifacts import create_markdown_artifact
from prefect.tasks import exponential_backoff

from pet_adoption.config import get_settings

# as tarefas que falam com a rede (o MLflow, a zona de chegada na nuvem) tentam
# de novo, com esperas que dobram (10, 20 e 40 s) e variam até a metade, para
# que muitas execuções não voltem todas ao mesmo tempo
_RETRIES = 3
_RETRY_DELAYS = exponential_backoff(backoff_factor=10)
_RETRY_JITTER = 0.5

# o ambiente dos comandos, sem um terminal: os registros em JSON e o MLflow sem
# as barras de progresso
_COMMAND_ENV = {
    "PET_ADOPTION_LOGGING__FORMAT": "json",
    "MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR": "false",
}


class CommandError(RuntimeError):
    """Um comando do projeto terminou com erro."""


def run_command(*command: str) -> str:
    """Roda um comando do projeto e leva a saída dele aos registros da tarefa.

    Os registros do comando saem em JSON, uma linha por evento, como na nuvem,
    e sem as barras de progresso do MLflow: sem um terminal, as cores do
    formato do console e as barras só atrapalham.

    Args:
        command: o comando e os argumentos, como `"dvc", "repro"`.

    Returns:
        A saída padrão do comando, com o resultado dele.

    Raises:
        CommandError: se o comando terminar com um código diferente de 0.
    """
    logger = get_run_logger()
    logger.info("Rodando: %s", shlex.join(command))
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        env=os.environ | _COMMAND_ENV,
        check=False,
    )
    for line in (result.stderr + result.stdout).splitlines():
        logger.info(line)
    if result.returncode:
        raise CommandError(
            f"O comando {shlex.join(command)} terminou "
            f"com o código {result.returncode}."
        )
    return result.stdout.strip()


@task(
    name="ingest",
    retries=_RETRIES,
    retry_delay_seconds=_RETRY_DELAYS,
    retry_jitter_factor=_RETRY_JITTER,
)
def ingest(source: str | None) -> str:
    """Anexa à extração os anúncios novos do lote, ou da zona de chegada."""
    return run_command(
        "pet-adoption", "ingest", *(["--source", source] if source else [])
    )


@task(name="train")
def train() -> str:
    """Prepara os dados e treina o modelo, pelo pipeline do DVC, até o treino.

    Sem novas tentativas: o treino é determinístico, e uma falha nele é um
    defeito, e não um problema passageiro.
    """
    return run_command("dvc", "repro", "train")


@task(
    name="evaluate",
    retries=_RETRIES,
    retry_delay_seconds=_RETRY_DELAYS,
    retry_jitter_factor=_RETRY_JITTER,
)
def evaluate() -> str:
    """Avalia o modelo e o registra no MLflow, pela última etapa do pipeline.

    A etapa fala com o servidor do MLflow, e por isso tenta de novo: as etapas
    anteriores, já executadas, não rodam outra vez.
    """
    return run_command("dvc", "repro", "evaluate")


@task(name="test-model")
def test_model() -> str:
    """Roda os testes do modelo no candidato do registro, o `@challenger`."""
    return run_command("pytest", "-m", "model", "--no-cov")


@task(
    name="promote",
    retries=_RETRIES,
    retry_delay_seconds=_RETRY_DELAYS,
    retry_jitter_factor=_RETRY_JITTER,
)
def promote() -> str:
    """Promove o candidato a `@champion`, se ele vencer a regra de seleção."""
    return run_command("pet-adoption", "promote")


@task(name="summarize")
def summarize(ingestion: str, promotion: str) -> str:
    """Resume a execução num artefato do Prefect, em Markdown.

    A quarentena entra no resumo: no fluxo agendado, ninguém lê o terminal, e
    os anúncios recusados pedem um exame.
    """
    quarantined = len(pd.read_csv(get_settings().paths.quarantine))
    summary = "\n".join(
        [
            "## O treino do modelo",
            "",
            f"- **A ingestão:** {ingestion}",
            f"- **A quarentena:** {quarantined} anúncios recusados pelo contrato"
            + (
                ", no arquivo da quarentena: eles pedem um exame."
                if quarantined
                else "."
            ),
            f"- **A promoção:** {promotion}",
        ]
    )
    create_markdown_artifact(
        markdown=summary, key="train-summary", description="O resumo do treino."
    )
    return summary


@flow(name="train-pipeline")
def train_pipeline(source: str | None = None) -> str:
    """Treina, avalia, testa e promove o modelo com os anúncios novos.

    Args:
        source: o lote, ou a pasta de lotes, a anexar à extração; sem ele, a
            zona de chegada da configuração.

    Returns:
        O resumo da execução.
    """
    ingestion = ingest(source)
    train()
    evaluate()
    test_model()
    promotion = promote()
    return summarize(ingestion, promotion)


if __name__ == "__main__":
    train_pipeline(*sys.argv[1:2])
