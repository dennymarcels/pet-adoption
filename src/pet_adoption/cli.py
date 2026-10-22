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

DATA_PATH = Path("data/raw/pets_adoption_br.csv")
MODEL_PATH = Path("artifacts/model.joblib")

app = typer.Typer(help="Previsão de adoção rápida de pets.")


def prepare_data(data_path):
    return add_derived_features(clean(add_target(load_listings(data_path))))


@app.command(help="Treina o modelo e o salva.")
def train(data_path: Path = DATA_PATH, model_path: Path = MODEL_PATH):
    train_data, _ = split(prepare_data(data_path))
    save_model(train_model(train_data), model_path)
    typer.echo(f"Modelo salvo em {model_path}")


@app.command(help="Avalia o modelo salvo no conjunto de teste.")
def evaluate(data_path: Path = DATA_PATH, model_path: Path = MODEL_PATH):
    _, test_data = split(prepare_data(data_path))
    metrics = evaluate_model(load_model(model_path), test_data)
    for name, value in metrics.items():
        typer.echo(f"{name}: {value:.3f}")


@app.command(help="Calcula a probabilidade de adoção rápida de cada anúncio de um CSV.")
def predict(input_path: Path, output_path: Path, model_path: Path = MODEL_PATH):
    listings = load_listings(input_path)
    probabilities = predict_proba(load_model(model_path), listings)
    pd.DataFrame({"id_pet": listings["id_pet"], "proba": probabilities}).to_csv(
        output_path, index=False
    )
    typer.echo(f"Predições salvas em {output_path}")


def main():
    app()


if __name__ == "__main__":
    main()
