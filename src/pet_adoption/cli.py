"""Linha de comando do `pet-adoption`: treino, avaliação e predição."""

__all__ = ["app", "prepare_data", "train", "evaluate", "predict", "main"]

from pathlib import Path

import pandas as pd
import typer

from pet_adoption.data.clean import add_target, clean
from pet_adoption.data.extract import load_listings
from pet_adoption.data.split import split
from pet_adoption.features.derive import add_derived_features
from pet_adoption.models.evaluate import evaluate as evaluate_model
from pet_adoption.models.persist import load_model, save_model
from pet_adoption.models.predict import predict_proba
from pet_adoption.models.train import train as train_model

_DATA_PATH = Path("data/raw/pets_adoption_br.csv")
_MODEL_PATH = Path("artifacts/model.joblib")

app = typer.Typer(help="Previsão de adoção rápida de pets.")


def prepare_data(data_path: Path) -> pd.DataFrame:
    """Lê os anúncios e aplica o alvo, a limpeza e os atributos derivados.

    Args:
        data_path: caminho do CSV dos anúncios.

    Returns:
        Os anúncios tratados, prontos para a separação em treino e teste.
    """
    return add_derived_features(clean(add_target(load_listings(data_path))))


@app.command()
def train(data_path: Path = _DATA_PATH, model_path: Path = _MODEL_PATH) -> None:
    """Treina o modelo e o salva."""
    train_data, _ = split(prepare_data(data_path))
    save_model(train_model(train_data), model_path)
    typer.echo(f"Modelo salvo em {model_path}")


@app.command()
def evaluate(data_path: Path = _DATA_PATH, model_path: Path = _MODEL_PATH) -> None:
    """Avalia o modelo salvo no conjunto de teste."""
    _, test_data = split(prepare_data(data_path))
    metrics = evaluate_model(load_model(model_path), test_data)
    for name, value in metrics.items():
        typer.echo(f"{name}: {value:.3f}")


@app.command()
def predict(
    input_path: Path, output_path: Path, model_path: Path = _MODEL_PATH
) -> None:
    """Calcula a probabilidade de adoção rápida de cada anúncio de um CSV."""
    listings = load_listings(input_path)
    probabilities = predict_proba(load_model(model_path), listings)
    pd.DataFrame({"id_pet": listings["id_pet"], "proba": probabilities}).to_csv(
        output_path, index=False
    )
    typer.echo(f"Predições salvas em {output_path}")


def main() -> None:
    """Executa a linha de comando."""
    app()


if __name__ == "__main__":
    main()
