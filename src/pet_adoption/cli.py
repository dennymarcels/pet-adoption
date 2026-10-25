"""Linha de comando do `pet-adoption`: treino, avaliação e predição."""

__all__ = ["app", "prepare_data", "train", "evaluate", "predict", "main"]

from pathlib import Path

import pandas as pd
import typer

from pet_adoption.config import get_settings
from pet_adoption.data.clean import add_target, clean
from pet_adoption.data.extract import load_listings
from pet_adoption.data.split import split
from pet_adoption.features.derive import add_derived_features
from pet_adoption.models.evaluate import evaluate as evaluate_model
from pet_adoption.models.persist import load_model, save_model
from pet_adoption.models.predict import predict_proba
from pet_adoption.models.train import train as train_model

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
def train(data_path: Path | None = None, model_path: Path | None = None) -> None:
    """Treina o modelo e o salva.

    Sem as opções, os caminhos vêm da configuração.
    """
    paths = get_settings().paths
    model_path = model_path or paths.model
    train_data, _ = split(prepare_data(data_path or paths.data))
    save_model(train_model(train_data), model_path)
    typer.echo(f"Modelo salvo em {model_path}")


@app.command()
def evaluate(data_path: Path | None = None, model_path: Path | None = None) -> None:
    """Avalia o modelo salvo no conjunto de teste.

    Sem as opções, os caminhos vêm da configuração.
    """
    paths = get_settings().paths
    _, test_data = split(prepare_data(data_path or paths.data))
    metrics = evaluate_model(load_model(model_path or paths.model), test_data)
    for name, value in metrics.items():
        typer.echo(f"{name}: {value:.3f}")


@app.command()
def predict(
    input_path: Path, output_path: Path, model_path: Path | None = None
) -> None:
    """Calcula a probabilidade de adoção rápida de cada anúncio de um CSV.

    Sem a opção, o caminho do modelo vem da configuração.
    """
    listings = load_listings(input_path)
    model = load_model(model_path or get_settings().paths.model)
    probabilities = predict_proba(model, listings)
    pd.DataFrame({"id_pet": listings["id_pet"], "proba": probabilities}).to_csv(
        output_path, index=False
    )
    typer.echo(f"Predições salvas em {output_path}")


def main() -> None:
    """Executa a linha de comando."""
    app()


if __name__ == "__main__":
    main()
