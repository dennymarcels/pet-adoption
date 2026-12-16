"""Testes das métricas de domínio e do provedor das métricas."""

import numpy as np
from conftest import points
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from pet_adoption.config import TelemetrySettings
from pet_adoption.serving.metrics import PredictionMetrics, create_meter_provider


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
