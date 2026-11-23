"""Testes da interface pública do pacote."""

import pet_adoption
from pet_adoption.serving.inference import load_inference_model


def test_package_exposes_only_the_inference_interface() -> None:
    assert sorted(pet_adoption.__all__) == [
        "InferenceModel",
        "ModelIntegrityError",
        "load_inference_model",
    ]
    assert pet_adoption.load_inference_model is load_inference_model
