"""Os fluxos do projeto, orquestrados pelo Prefect: o treino e o monitoramento.

Os fluxos só chamam os comandos do projeto, a CLI do pacote e o DVC, sem lógica
própria: o grafo das etapas e o cache ficam no `dvc.yaml`, e cada etapa, num
comando do pacote. Cada tarefa roda um comando e leva a saída dele aos
registros da tarefa, na interface do Prefect.

O monitoramento roda a cada lote que chega e toda semana; quando a evidência
pede o retreino, ele emite o evento que dispara o treino. Na nuvem, a
implantação (`prefect.yaml`) roda o treino com `publish`: os dados vêm do
remoto do DVC no começo e voltam a ele no fim, com o cache das etapas, e os
ponteiros novos (o `dvc.lock` e o da extração) seguem num pull request, que o
GitHub integra sozinho quando a integração contínua passa.

Para rodar na sua máquina, com o servidor do Prefect e o do MLflow ligados:
    uv run just pipeline
    uv run just monitor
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
    "pull_data",
    "push_data",
    "commit_data",
    "open_pull_request",
    "train_pipeline",
    "RETRAIN_EVENT",
    "monitor",
    "summarize_monitoring",
    "request_retraining",
    "monitor_pipeline",
]

import os
import shlex
import subprocess
import sys

import pandas as pd
from prefect import flow, get_run_logger, task
from prefect.artifacts import create_markdown_artifact
from prefect.events import emit_event
from prefect.runtime import flow_run
from prefect.tasks import exponential_backoff

from pet_adoption.config import get_settings
from pet_adoption.models.registry import PROMOTED
from pet_adoption.monitoring import RETRAIN_REQUESTED
from pipelines.telemetry import measure_flow, quarantine_share

# as tarefas que falam com a rede (o MLflow, a zona de chegada na nuvem) tentam
# de novo, com esperas que dobram (10, 20 e 40 s) e variam até a metade, para
# que muitas execuções não voltem todas ao mesmo tempo
_RETRIES = 3
_RETRY_DELAYS = exponential_backoff(backoff_factor=10)
_RETRY_JITTER = 0.5

# o ambiente dos comandos, sem um terminal: os registros em JSON, o MLflow sem
# as barras de progresso e os erros da CLI no formato do Python, e não no quadro
# do Rich, com o código de cada chamada e milhares de linhas nos registros
_COMMAND_ENV = {
    "PET_ADOPTION_LOGGING__FORMAT": "json",
    "MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR": "false",
    "TYPER_STANDARD_TRACEBACK": "1",
}

# a mensagem do commit dos dados, que é também o título do pull request
DATA_COMMIT = "chore(data): anexa os anúncios novos e retreina o modelo"

# o evento que o monitoramento emite quando a evidência pede o retreino: o
# gatilho da implantação do treino o espera
RETRAIN_EVENT = "pet-adoption.retrain.requested"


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
def train(pull: bool = False) -> str:
    """Prepara os dados e treina o modelo, pelo pipeline do DVC, até o treino.

    Sem novas tentativas: o treino é determinístico, e uma falha nele é um
    defeito, e não um problema passageiro.

    Args:
        pull: se o DVC busca no remoto as saídas de uma etapa que já rodou com as
            mesmas entradas em outra máquina, pelo cache das etapas, em vez de
            rodá-la de novo.
    """
    return run_command("dvc", "repro", *(["--pull"] if pull else []), "train")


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
    """Roda os testes do modelo no candidato do registro, o `@challenger`.

    Só a pasta dos testes do modelo é coletada: a imagem dos treinos não tem as
    dependências dos outros testes, como a interface.
    """
    return run_command("pytest", "-m", "model", "tests/model", "--no-cov")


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


@task(
    name="pull-data",
    retries=_RETRIES,
    retry_delay_seconds=_RETRY_DELAYS,
    retry_jitter_factor=_RETRY_JITTER,
)
def pull_data() -> str:
    """Traz do remoto do DVC os dados da versão do repositório."""
    return run_command("dvc", "pull")


@task(
    name="push-data",
    retries=_RETRIES,
    retry_delay_seconds=_RETRY_DELAYS,
    retry_jitter_factor=_RETRY_JITTER,
)
def push_data() -> str:
    """Leva ao remoto do DVC os dados novos e o cache das etapas.

    Com o cache das etapas no remoto, a próxima máquina que rodar uma etapa
    com as mesmas entradas busca as saídas dela, em vez de rodá-la de novo
    (`dvc repro --pull`): é o caso dos lotes que voltam antes de o pull request
    dos dados ser integrado.
    """
    return run_command("dvc", "push", "--run-cache")


@task(name="commit-data")
def commit_data() -> str | None:
    """Grava os ponteiros novos do DVC num commit, numa branch própria.

    Returns:
        A branch do commit, com o nome da execução; nenhuma, se os ponteiros
        não mudaram (nenhum anúncio novo): nada a revisar.
    """
    if not run_command("git", "status", "--porcelain", "--untracked-files=no"):
        get_run_logger().info("Os dados não mudaram: nada a revisar.")
        return None
    branch = f"data/{flow_run.get_name()}"
    run_command("git", "switch", "--create", branch)
    run_command("git", "commit", "--all", "--message", DATA_COMMIT)
    return branch


@task(
    name="open-pull-request",
    retries=_RETRIES,
    retry_delay_seconds=_RETRY_DELAYS,
    retry_jitter_factor=_RETRY_JITTER,
)
def open_pull_request(branch: str, summary: str) -> str:
    """Empurra a branch dos dados, abre o pull request e pede a integração.

    A integração é automática, por squash, quando a integração contínua passa:
    a `main` exige a verificação, e os alertas da quarentena e da promoção, no
    Grafana, ficam no lugar da revisão de uma pessoa.

    Returns:
        O endereço do pull request.
    """
    run_command("git", "push", "--set-upstream", "origin", branch)
    url = run_command(
        "gh",
        "pr",
        "create",
        "--base",
        "main",
        "--head",
        branch,
        "--title",
        DATA_COMMIT,
        "--body",
        summary,
    )
    run_command("gh", "pr", "merge", url, "--auto", "--squash")
    return url


@flow(name="train-pipeline")
def train_pipeline(source: str | None = None, publish: bool = False) -> str:
    """Treina, avalia, testa e promove o modelo com os anúncios novos.

    Args:
        source: o lote, ou a pasta de lotes, a anexar à extração; sem ele, a
            zona de chegada da configuração.
        publish: se os dados vêm do remoto do DVC e voltam a ele, com o pull
            request dos ponteiros novos, como na nuvem.

    Returns:
        O resumo da execução.
    """
    with measure_flow("train-pipeline") as run:
        if publish:
            pull_data()
        ingestion = ingest(source)
        train(pull=publish)
        evaluate()
        test_model()
        promotion = promote()
        summary = summarize(ingestion, promotion)
        run.record_training(
            quarantine_share(get_settings().paths), PROMOTED in promotion
        )
        if publish:
            push_data()
            branch = commit_data()
            if branch:
                open_pull_request(branch, summary)
        return summary


@task(
    name="monitor",
    retries=_RETRIES,
    retry_delay_seconds=_RETRY_DELAYS,
    retry_jitter_factor=_RETRY_JITTER,
)
def monitor(labels: str | None) -> str:
    """Compara as predições com o treino e, com o lote, com os rótulos."""
    return run_command(
        "pet-adoption", "monitor", *(["--labels", labels] if labels else [])
    )


@task(name="summarize-monitoring")
def summarize_monitoring(report: str) -> str:
    """Resume o monitoramento num artefato do Prefect, em Markdown."""
    summary = "\n".join(
        ["## O monitoramento do modelo", ""]
        + [f"- {line}" for line in report.splitlines() if line.strip()]
    )
    create_markdown_artifact(
        markdown=summary,
        key="monitoring-summary",
        description="O resumo do monitoramento.",
    )
    return summary


@task(name="request-retraining")
def request_retraining(reasons: str) -> None:
    """Emite o evento que dispara o treino, com o que pede o retreino."""
    emit_event(
        event=RETRAIN_EVENT,
        resource={"prefect.resource.id": f"pet-adoption.monitoring.{flow_run.id}"},
        payload={"reasons": reasons},
    )


@flow(name="monitor-pipeline")
def monitor_pipeline(labels: str | None = None) -> bool:
    """Monitora o modelo em produção e pede o retreino, se a evidência pedir.

    Args:
        labels: o lote completo que chegou, com os rótulos; sem ele, só o drift.

    Returns:
        Se o retreino foi pedido.
    """
    with measure_flow("monitor-pipeline"):
        report = monitor(labels)
        summarize_monitoring(report)
        reasons = [
            line for line in report.splitlines() if line.startswith(RETRAIN_REQUESTED)
        ]
        if reasons:
            request_retraining(reasons[0])
        return bool(reasons)


if __name__ == "__main__":
    # `monitor`, para o monitoramento, como em `uv run just monitor <lote>`; o
    # lote do treino, se vier no comando, como em `uv run just pipeline <lote>`
    arguments = sys.argv[1:]
    if arguments[:1] == ["monitor"]:
        monitor_pipeline(arguments[1] if len(arguments) > 1 else None)
    else:
        train_pipeline(arguments[0] if arguments else None)
