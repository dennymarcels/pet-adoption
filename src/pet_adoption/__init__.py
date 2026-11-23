"""Previsão de adoção rápida de pets.

A interface pública do pacote é a de inferência: carregar do registro o modelo
em produção, conferido pelo hash, e calcular as probabilidades dos anúncios.
"""

__all__ = ["InferenceModel", "ModelIntegrityError", "load_inference_model"]

from importlib.metadata import version

from pet_adoption.serving.inference import (
    InferenceModel,
    ModelIntegrityError,
    load_inference_model,
)

__version__ = version("pet-adoption")
