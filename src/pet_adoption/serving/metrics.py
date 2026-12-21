"""Métricas da API de predição, pelo OpenTelemetry.

As métricas das requisições (a duração, o volume, os erros e as requisições em
andamento) vêm da telemetria nativa do FastAPI; as de domínio, o que o modelo
prevê, vêm daqui. O provedor junta as 2 e as envia, de tempos em tempos, ao
receptor OTLP da configuração. Sem o receptor, não há provedor: a API não mede
nem envia nada.

A saturação, o quanto a API usa do que tem, vem das métricas do processo: a
memória residente e o tempo de CPU. As da máquina ficam de fora: no Cloud Run,
a máquina é da plataforma, e não da API.
"""

__all__ = [
    "SERVICE_NAME",
    "create_meter_provider",
    "measure_process",
    "PredictionMetrics",
]

from collections.abc import Iterator
from contextlib import contextmanager

import numpy as np
from numpy.typing import NDArray
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
from opentelemetry.metrics import MeterProvider as BaseMeterProvider
from opentelemetry.metrics import NoOpMeterProvider
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

from pet_adoption import __version__
from pet_adoption.config import TelemetrySettings

# o nome do serviço nas métricas: no Prometheus, o rótulo job
SERVICE_NAME = "pet-adoption-api"

# as faixas do histograma da probabilidade, de 0,1 em 0,1
_PROBABILITY_BUCKETS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]

# as métricas do processo: a memória residente e o tempo de CPU, em modo usuário
# e em modo sistema; o instrumentador mede também a máquina, se a configuração
# pedir
_PROCESS_METRICS: dict[str, list[str] | None] = {
    "process.memory.usage": None,
    "process.cpu.time": ["user", "system"],
}


def create_meter_provider(
    settings: TelemetrySettings, service_name: str = SERVICE_NAME
) -> MeterProvider | None:
    """Cria o provedor que envia as métricas ao receptor OTLP da configuração.

    O recurso identifica quem envia: o nome do serviço, a versão do pacote e um
    identificador gerado para cada processo (`service.instance.id`), que separa
    as instâncias da API.

    Args:
        settings: o endereço do receptor e o intervalo entre os envios.
        service_name: o nome do serviço; o padrão é o da API.

    Returns:
        O provedor, ou `None` se a configuração não tem o receptor.
    """
    if settings.endpoint is None:
        return None
    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=str(settings.endpoint)),
        export_interval_millis=settings.export_interval * 1000,
    )
    resource = Resource.create(
        {"service.name": service_name, "service.version": __version__}
    )
    return MeterProvider(metric_readers=[reader], resource=resource)


@contextmanager
def measure_process(provider: BaseMeterProvider | None) -> Iterator[None]:
    """Mede a memória e a CPU do processo no provedor, enquanto o bloco dura.

    O instrumentador é um só por processo: ao fim do bloco, ele é desfeito e
    pode medir para outro provedor (nos testes, cada aplicação tem o seu).

    Args:
        provider: o provedor das métricas, ou `None`, sem o receptor.
    """
    if provider is None:
        yield
        return
    instrumentor = SystemMetricsInstrumentor(config=_PROCESS_METRICS)
    instrumentor.instrument(meter_provider=provider)
    try:
        yield
    finally:
        instrumentor.uninstrument()


class PredictionMetrics:
    """As métricas de domínio: a probabilidade prevista e a decisão de cada anúncio.

    Conta também as predições que o registro das predições não gravou: a
    predição sai mesmo assim, e a perda aparece nas métricas.

    As 2 levam a versão do modelo, que separa o canário da versão estável; o
    anúncio nunca vira atributo, para que o número de séries não cresça com os
    anúncios.
    """

    def __init__(self, provider: BaseMeterProvider | None) -> None:
        """Cria os instrumentos no provedor; sem ele, os registros não fazem nada.

        Args:
            provider: o provedor das métricas, ou `None`, sem o receptor.
        """
        meter = (provider or NoOpMeterProvider()).get_meter(__name__, __version__)
        self._probability = meter.create_histogram(
            "pet_adoption.prediction.probability",
            unit="1",
            description="A probabilidade de adoção em até 30 dias prevista.",
            explicit_bucket_boundaries_advisory=_PROBABILITY_BUCKETS,
        )
        self._predictions = meter.create_counter(
            "pet_adoption.predictions",
            unit="{prediction}",
            description="As predições, pela decisão de adoção em até 30 dias.",
        )
        self._unrecorded = meter.create_counter(
            "pet_adoption.predictions.unrecorded",
            unit="{prediction}",
            description="As predições que o registro das predições não gravou.",
        )

    def record(
        self,
        probabilities: NDArray[np.float64],
        predictions: list[bool],
        model_version: str,
    ) -> None:
        """Registra as predições de uma requisição; num lote, cada anúncio conta.

        Args:
            probabilities: a probabilidade de adoção de cada anúncio.
            predictions: a decisão de cada anúncio, na mesma ordem.
            model_version: a versão do modelo que as calculou.
        """
        for probability, adopted in zip(probabilities, predictions, strict=True):
            self._probability.record(
                float(probability), {"model.version": model_version}
            )
            self._predictions.add(
                1, {"model.version": model_version, "adopted": adopted}
            )

    def record_unrecorded(self, count: int, model_version: str) -> None:
        """Conta as predições de uma requisição que o registro não gravou.

        Args:
            count: quantas predições se perderam.
            model_version: a versão do modelo que as calculou.
        """
        self._unrecorded.add(count, {"model.version": model_version})
