"""Testes das métricas de domínio e do provedor das métricas."""

import numpy as np
from conftest import points
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from pet_adoption.config import TelemetrySettings
from pet_adoption.serving.metrics import (
    PredictionMetrics,
    create_meter_provider,
    measure_process,
)


def test_without_the_receiver_there_is_no_provider() -> None:
    settings = TelemetrySettings(endpoint=None, export_interval=15)

    assert create_meter_provider(settings) is None


def test_with_the_receiver_the_provider_is_created() -> None:
    settings = TelemetrySettings(
        endpoint="http://127.0.0.1:9090/api/v1/otlp/v1/metrics", export_interval=15
    )

    provider = create_meter_provider(settings)

    assert isinstance(provider, MeterProvider)
    provider.shutdown()


def test_each_listing_is_counted_by_the_decision_and_the_model_version() -> None:
    reader = InMemoryMetricReader()
    metrics = PredictionMetrics(MeterProvider(metric_readers=[reader]))

    metrics.record(np.array([0.2, 0.7, 0.9]), [False, True, True], "3")

    counts = {
        (point.attributes["model.version"], point.attributes["adopted"]): point.value
        for point in points(reader, "pet_adoption.predictions")
    }
    assert counts == {("3", False): 1, ("3", True): 2}


def test_probabilities_fall_in_buckets_of_a_tenth() -> None:
    reader = InMemoryMetricReader()
    metrics = PredictionMetrics(MeterProvider(metric_readers=[reader]))

    metrics.record(np.array([0.05, 0.55, 0.57]), [False, True, True], "3")

    (point,) = points(reader, "pet_adoption.prediction.probability")
    assert point.attributes == {"model.version": "3"}
    assert point.count == 3
    # as faixas vão até 0,1, 0,2, ..., 1,0 e, por fim, o infinito
    assert list(point.bucket_counts) == [1, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0]


def test_without_a_provider_recording_does_nothing() -> None:
    PredictionMetrics(None).record(np.array([0.7]), [True], "3")


def test_memory_and_cpu_of_the_process_are_measured_while_the_block_lasts() -> None:
    reader = InMemoryMetricReader()

    with measure_process(MeterProvider(metric_readers=[reader])):
        data = reader.get_metrics_data()

    assert data is not None
    names = {
        metric.name
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
    }
    assert names == {"process.memory.usage", "process.cpu.time"}


def test_cpu_time_is_split_between_user_and_system_mode() -> None:
    reader = InMemoryMetricReader()

    with measure_process(MeterProvider(metric_readers=[reader])):
        modes = {
            point.attributes["type"] for point in points(reader, "process.cpu.time")
        }

    assert modes == {"user", "system"}


def test_after_the_block_the_process_is_measured_for_another_provider() -> None:
    first, second = InMemoryMetricReader(), InMemoryMetricReader()
    with measure_process(MeterProvider(metric_readers=[first])):
        pass

    with measure_process(MeterProvider(metric_readers=[second])):
        (memory,) = points(second, "process.memory.usage")

    assert memory.value > 0
