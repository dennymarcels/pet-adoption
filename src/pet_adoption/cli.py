"""Linha de comando do `pet-adoption`: do preparo dos dados à API de predição."""

__all__ = [
    "app",
    "options",
    "start",
    "prepare_data",
    "parse_overrides",
    "ingest",
    "prepare",
    "train",
    "evaluate",
    "promote",
    "tune",
    "predict",
    "monitor",
    "serve",
    "main",
]

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import pandas as pd
import structlog
import typer
import yaml

from pet_adoption import __version__
from pet_adoption.config import (
    MonitoringSettings,
    SelectionSettings,
    Settings,
    TuningSettings,
    get_settings,
    load_experiment,
)
from pet_adoption.data.clean import add_target
from pet_adoption.data.extract import load_listings
from pet_adoption.data.ingest import ingest as ingest_batches
from pet_adoption.data.split import split
from pet_adoption.data.validate import validate_raw
from pet_adoption.features.columns import INPUT_COLUMNS
from pet_adoption.logs import configure_logging
from pet_adoption.models.evaluate import evaluate as evaluate_model
from pet_adoption.models.persist import load_model, save_experiment, save_model
from pet_adoption.models.registry import Promotion, log_evaluation
from pet_adoption.models.registry import promote as promote_model
from pet_adoption.models.train import train as train_model
from pet_adoption.models.tune import tune as tune_model
from pet_adoption.monitoring import RETRAIN_REQUESTED
from pet_adoption.monitoring.predictions import create_prediction_log
from pet_adoption.serving.inference import load_inference_model
from pet_adoption.serving.schemas import accepted_by_contract

app = typer.Typer(help="Previsão de adoção rápida de pets.")
_logger = structlog.get_logger(__name__)


def _show_version(value: bool) -> None:
    """Mostra a versão instalada e encerra, quando a opção `--version` é usada."""
    if value:
        typer.echo(f"pet-adoption {__version__}")
        raise typer.Exit()


@app.callback()
def options(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_show_version,
            is_eager=True,
            help="Mostra a versão instalada e sai.",
        ),
    ] = False,
) -> None:
    """Opções da linha de comando, válidas antes de qualquer comando."""


def start(command: str) -> Settings:
    """Lê a configuração, configura os registros e identifica a execução.

    Args:
        command: o nome do comando, repetido em todos os eventos da execução.

    Returns:
        A configuração do projeto.
    """
    settings = get_settings()
    configure_logging(settings.logging)
    structlog.contextvars.bind_contextvars(command=command, run_id=uuid4().hex[:8])
    return settings


def prepare_data(data_path: Path, quarantine_path: Path) -> pd.DataFrame:
    """Lê e valida os anúncios e cria o alvo.

    A limpeza e os atributos derivados ficam no modelo: os anúncios saem
    brutos, como a predição os recebe.

    Args:
        data_path: caminho do CSV dos anúncios.
        quarantine_path: caminho do CSV da quarentena, com as linhas inválidas.

    Returns:
        Os anúncios válidos, com o alvo, prontos para a separação em treino e teste.
    """
    return add_target(validate_raw(load_listings(data_path), quarantine_path))


def parse_overrides(overrides: list[str]) -> dict[str, Any]:
    """Monta o dicionário aninhado das sobrescritas da opção `--set`.

    Cada sobrescrita tem a forma `campo.subcampo=valor`, e o valor é lido como
    YAML, como no arquivo do experimento.

    Args:
        overrides: as sobrescritas, na ordem da linha de comando.

    Returns:
        Os valores, aninhados como no arquivo do experimento.

    Raises:
        typer.BadParameter: se uma sobrescrita não tiver o sinal de igual.

    Examples:
        >>> parse_overrides(["model.n_estimators=50", "seed=7"])
        {'model': {'n_estimators': 50}, 'seed': 7}
    """
    values: dict[str, Any] = {}
    for override in overrides:
        key, equals, value = override.partition("=")
        if not equals:
            raise typer.BadParameter(
                f"use campo=valor, e não {override!r}", param_hint="'--set'"
            )
        *parents, field = key.split(".")
        target = values
        for parent in parents:
            target = target.setdefault(parent, {})
        target[field] = yaml.safe_load(value)
    return values


@app.command()
def ingest(source: str | None = None) -> None:
    """Anexa à extração os anúncios novos dos lotes que chegaram.

    A origem é o arquivo de um lote ou uma pasta de lotes, local ou na nuvem
    (gs://...); sem a opção, a zona de chegada, `paths.incoming`. Os anúncios
    cujo `id_pet` já está na extração, `paths.data`, são descartados, menos os
    que estão na quarentena, `paths.quarantine`: esses são correções e
    substituem a linha antiga.
    """
    paths = start("ingest").paths
    result = ingest_batches(source or paths.incoming, paths.data, paths.quarantine)
    typer.echo(
        f"Anúncios novos na extração: {result.new}. "
        f"Corrigidos da quarentena: {result.corrected}. "
        f"Lotes lidos: {result.batches}. Repetidos descartados: {result.repeated}."
    )


@app.command()
def prepare(data_path: Path | None = None) -> None:
    """Valida os anúncios brutos e grava os válidos, com o alvo, e a quarentena.

    Sem a opção, o caminho dos anúncios brutos vem da configuração. Os anúncios
    válidos vão para `paths.prepared`, e as linhas inválidas, para
    `paths.quarantine`.
    """
    paths = start("prepare").paths
    data = prepare_data(data_path or paths.data, paths.quarantine)
    paths.prepared.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(paths.prepared, index=False)
    _logger.info("prepared_data_saved", path=str(paths.prepared), rows=len(data))


@app.command()
def train(
    data_path: Path | None = None,
    model_path: Path | None = None,
    experiment_path: Path | None = None,
    overrides: Annotated[
        list[str] | None,
        typer.Option(
            "--set",
            help=(
                "Sobrescreve um valor do experimento só nesta execução, como "
                "model.C=0.5; pode se repetir."
            ),
        ),
    ] = None,
) -> None:
    """Treina o modelo do experimento e o salva, com o experimento usado ao lado.

    Lê os anúncios preparados pelo comando `prepare`. Sem as opções, os
    caminhos vêm da configuração. O experimento usado, já com as sobrescritas, é
    gravado com o nome do modelo e a extensão `.yaml`.
    """
    paths = start("train").paths
    experiment = load_experiment(
        experiment_path or paths.experiment, parse_overrides(overrides or [])
    )
    train_data, _ = split(load_listings(data_path or paths.prepared))
    model_path = model_path or paths.model
    save_model(train_model(train_data, experiment), model_path)
    save_experiment(experiment, model_path.with_suffix(".yaml"))


@app.command()
def evaluate(
    data_path: Path | None = None,
    model_path: Path | None = None,
    raw_data_path: Path | None = None,
) -> None:
    """Avalia o modelo salvo no conjunto de teste e registra a avaliação no MLflow.

    Lê os anúncios preparados pelo comando `prepare`. Sem as opções, os
    caminhos vêm da configuração; os dados brutos só entram no registro, pelo hash. As
    métricas são o resultado do comando, e por isso saem na saída padrão, e
    não nos registros. Os anúncios de treino que o contrato da API aceita, com
    a probabilidade prevista, vão para a execução como a referência do
    monitoramento.
    """
    settings = start("evaluate")
    paths = settings.paths
    model_path = model_path or paths.model
    train_data, test_data = split(load_listings(data_path or paths.prepared))
    model = load_model(model_path)
    # a referência é o que a API atende: os anúncios de treino que o contrato
    # dela aceita, sem os erros de cadastro que a limpeza do modelo conserta
    servable = train_data.loc[accepted_by_contract(train_data), INPUT_COLUMNS]
    reference = servable.assign(probabilidade=model.predict_proba(servable)[:, 1])
    metrics = evaluate_model(model, test_data)
    for name, value in metrics.items():
        typer.echo(f"{name}: {value:.3f}")
    log_evaluation(
        settings.mlflow,
        model,
        metrics,
        test_data,
        model_path=model_path,
        data_path=raw_data_path or paths.data,
        reference=reference,
    )


@app.command()
def promote(data_path: Path | None = None) -> None:
    """Promove o candidato do registro a `@champion`, se ele vencer a regra de seleção.

    Compara o candidato (`@challenger`) com o campeão pela validação cruzada
    nos dados de treino; sem a opção, o caminho dos anúncios preparados vem da
    configuração. Rode depois dos testes do modelo: `just promote` roda os 2.
    """
    settings = start("promote")
    train_data, _ = split(load_listings(data_path or settings.paths.prepared))
    result = promote_model(settings.mlflow, SelectionSettings(), train_data)
    typer.echo(_describe(result))


def _describe(result: Promotion) -> str:
    """Descreve o resultado da promoção para quem rodou o comando."""
    if result.champion is None:
        return f"Versão {result.challenger} promovida a @champion: não havia campeão."
    if result.champion == result.challenger:
        return f"A versão {result.challenger} já é a @champion."
    if result.contract_changed:
        return (
            f"Versão {result.challenger} promovida a @champion, no lugar da versão "
            f"{result.champion}: o contrato de entrada mudou."
        )
    if result.retrained:
        return (
            f"Versão {result.challenger} promovida a @champion, no lugar da versão "
            f"{result.champion}: o mesmo experimento, treinado com os dados mais "
            "recentes."
        )
    if result.promoted:
        return (
            f"Versão {result.challenger} promovida a @champion, "
            f"no lugar da versão {result.champion}."
        )
    return (
        f"Versão {result.challenger} recusada: "
        f"a versão {result.champion} continua @champion."
    )


@app.command()
def tune(
    data_path: Path | None = None,
    output_path: Path | None = None,
) -> None:
    """Busca o algoritmo e os hiperparâmetros e grava o melhor experimento.

    A busca usa só os dados de treino, pela validação cruzada da regra de
    seleção; sem a opção, o caminho dos anúncios preparados vem da configuração. O
    melhor experimento vai para o arquivo de `configs/tuning.yaml`, ou para o
    da opção `--output-path`, e é treinável pelo pipeline.
    """
    settings = start("tune")
    train_data, _ = split(load_listings(data_path or settings.paths.prepared))
    tuning = TuningSettings()
    if output_path:
        tuning = tuning.model_copy(update={"output": output_path})
    best = tune_model(settings.mlflow, tuning, SelectionSettings(), train_data)
    typer.echo(f"Melhor experimento: {best.model.name}")


@app.command()
def predict(input_path: Path, output_path: Path) -> None:
    """Calcula a probabilidade de adoção rápida de cada anúncio bruto de um CSV.

    Usa o modelo em produção, o `@champion` do registro, conferido pelo hash:
    precisa do servidor do MLflow ligado. O modelo recebe os anúncios como
    estão: a limpeza é o primeiro passo dele.
    """
    settings = start("predict").mlflow
    listings = load_listings(input_path)
    model = load_inference_model(settings.tracking_uri, settings.model_name)
    probabilities = model.predict_proba(listings)
    pd.DataFrame({"id_pet": listings["id_pet"], "proba": probabilities}).to_csv(
        output_path, index=False
    )
    _logger.info(
        "predictions_saved",
        path=str(output_path),
        rows=len(listings),
        version=model.version,
    )


@app.command()
def monitor(
    labels: Annotated[
        str | None,
        typer.Option(
            help=(
                "O lote completo que chegou, com o id_pet e o alvo, local ou na "
                "nuvem (gs://...): as predições dos anúncios dele são comparadas "
                "com os rótulos."
            )
        ),
    ] = None,
    window_days: Annotated[
        int | None,
        typer.Option(
            min=1,
            help="Os dias da janela do drift, até agora; o padrão vem da configuração.",
        ),
    ] = None,
) -> None:
    """Compara as predições com o treino e os rótulos e diz se pedem o retreino.

    O drift compara as predições da janela de `configs/monitoring.yaml`, feitas
    pelo `@champion`, com os dados de treino dele; com o lote completo, a ROC
    AUC realizada é comparada com a do teste. A execução fica no experimento do
    monitoramento do MLflow, com os relatórios. Precisa do banco das predições
    (`predictions.database_url`), do servidor do MLflow e do extra `monitoring`.
    """
    settings = start("monitor")
    prediction_log = create_prediction_log(settings.predictions)
    if prediction_log is None:
        raise typer.BadParameter(
            "configure o banco das predições, predictions.database_url",
            param_hint="'PET_ADOPTION_PREDICTIONS__DATABASE_URL'",
        )
    # o monitoramento é uma funcionalidade opcional, do extra monitoring: só
    # este comando importa o Evidently
    from pet_adoption.monitoring.history import (
        describe,
        load_champion,
        log_monitoring,
        monitor_window,
    )

    rules = MonitoringSettings()
    if window_days is not None:
        rules = rules.model_copy(update={"window_days": window_days})
    champion = load_champion(settings.mlflow)
    end = datetime.now(UTC)
    window = (end - timedelta(days=rules.window_days), end)
    label_frame = (
        pd.read_csv(labels, usecols=["id_pet", "adotado_rapido"]) if labels else None
    )
    result = monitor_window(prediction_log, champion, rules, window, label_frame)
    prediction_log.dispose()
    log_monitoring(settings.mlflow, result, champion, window, labels)
    for line in describe(result, champion, window, rules):
        typer.echo(line)
    if result.monitoring.retrain:
        typer.echo(f"{RETRAIN_REQUESTED}: " + "; ".join(result.monitoring.reasons))
    else:
        typer.echo("Nenhum retreino: a evidência não passa dos limiares.")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    """Serve o modelo em produção, o `@champion` do registro, por uma API HTTP.

    Precisa do extra `serving` e do servidor do MLflow ligado. A documentação
    interativa da API fica em `/docs`. A opção `--reload` reinicia a API
    quando o código muda, no desenvolvimento.
    """
    start("serve")
    # a API é uma funcionalidade opcional, do extra serving: só este comando a importa
    from pet_adoption.serving.api import run

    run(host, port, reload)


def main() -> None:
    """Executa a linha de comando."""
    app()


if __name__ == "__main__":
    main()
