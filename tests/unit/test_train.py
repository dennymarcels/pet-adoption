"""Testes da montagem e do treino do modelo."""

from conftest import ListingFactory

from pet_adoption.features.columns import FEATURES
from pet_adoption.models.train import build_model, train


def test_every_feature_goes_through_the_preprocessing() -> None:
    preprocessing = build_model().named_steps["preprocessing"]
    columns = [column for _, _, group in preprocessing.transformers for column in group]
    assert sorted(columns) == sorted(FEATURES)


def test_model_trains_and_predicts_with_missing_values(
    make_prepared_data: ListingFactory,
) -> None:
    data = make_prepared_data(
        {"adotado_rapido": "Sim", "idade_meses": None, "vacinado": None},
        {"adotado_rapido": "Nao", "taxa_adocao": None, "castrado": None},
    )

    model = train(data)

    assert model.predict_proba(data[FEATURES]).shape == (2, 2)
