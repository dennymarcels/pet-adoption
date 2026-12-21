"""As métricas dos fluxos, pelo OpenTelemetry, enviadas no fim de cada execução.

Um fluxo é um processo em lote: ele não fica no ar para ser lido, e uma falha
pode ser não rodar. Por isso, cada execução envia, antes de o processo sair, a
duração e o resultado e, com sucesso, o horário do último sucesso, que o
alerta compara com o relógio: um fluxo que parou de rodar fica sem sucesso
novo. Envia também o pico da memória, o do fluxo mais o do maior comando que
ele rodou, e, no treino, a proporção da quarentena e se houve promoção.

As métricas vão ao mesmo receptor da API, o grupo `telemetry` da
configuração, com outro nome de serviço; sem o receptor, nada é medido.
"""

__all__ = ["SERVICE_NAME", "FlowRun", "measure_flow", "quarantine_share"]

import resource
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import pandas as pd

from pet_adoption.config import PathsSettings, get_settings
from pet_adoption.serving.metrics import create_meter_provider

# o nome do serviço nas métricas: no Prometheus, o rótulo job
SERVICE_NAME = "pet-adoption-pipelines"


@dataclass
class FlowRun:
    """O que uma execução do treino mede além do que todo fluxo mede.

    Attributes:
        training: a proporção da quarentena e a promoção (1, se o treino trocou
            o `@champion`), vazias fora do treino.
    """

    training: dict[str, float] = field(default_factory=dict)

    def record_training(self, quarantine_share: float, promoted: bool) -> None:
        """Guarda as medidas do treino, enviadas no fim da execução."""
        self.training = {
            "quarantine_share": quarantine_share,
            "promoted": float(promoted),
        }


def _memory_peak() -> int:
    """O pico da memória residente, em bytes: o do fluxo mais o do maior comando.

    O fluxo roda um comando de cada vez, e cada um num processo próprio: a soma
    do processo do fluxo com o maior processo filho é o teto do que a execução
    ocupou ao mesmo tempo. No Linux, o `ru_maxrss` vem em kibibytes.
    """
    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    children = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return (own + children) * 1024


@contextmanager
def measure_flow(name: str) -> Iterator[FlowRun]:
    """Mede a execução de um fluxo e envia as métricas no fim, mesmo com falha.

    Args:
        name: o nome do fluxo, como `train-pipeline`: o rótulo `flow` das métricas.

    Yields:
        Onde o treino guarda as medidas próprias.
    """
    provider = create_meter_provider(get_settings().telemetry, SERVICE_NAME)
    run = FlowRun()
    start = time.monotonic()
    result = "failure"
    try:
        yield run
        result = "success"
    finally:
        if provider is not None:
            meter = provider.get_meter(__name__)
            attributes = {"flow": name}
            meter.create_counter(
                "pet_adoption.flow.runs", description="As execuções dos fluxos."
            ).add(1, attributes | {"result": result})
            meter.create_histogram(
                "pet_adoption.flow.duration",
                unit="s",
                description="A duração das execuções dos fluxos.",
            ).record(time.monotonic() - start, attributes | {"result": result})
            meter.create_gauge(
                "pet_adoption.flow.memory.peak",
                unit="By",
                description="O pico da memória do fluxo e do maior comando dele.",
            ).set(_memory_peak(), attributes)
            if result == "success":
                meter.create_gauge(
                    "pet_adoption.flow.last_success",
                    unit="s",
                    description="O horário do último sucesso, em segundos Unix.",
                ).set(time.time(), attributes)
            for measure, value in run.training.items():
                meter.create_gauge(
                    f"pet_adoption.train.{measure}",
                    description="A quarentena e a promoção do último treino.",
                ).set(value, attributes)
            # o envio antes de o processo sair: o fluxo não espera o intervalo
            provider.shutdown()


def quarantine_share(paths: PathsSettings) -> float:
    """A proporção dos anúncios recusados pela preparação, na quarentena."""
    quarantined = len(pd.read_csv(paths.quarantine))
    prepared = len(pd.read_csv(paths.prepared))
    total = quarantined + prepared
    return quarantined / total if total else 0.0
