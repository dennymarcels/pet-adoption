from pet_adoption.data.clean import clean
from pet_adoption.features.columns import FEATURES
from pet_adoption.features.derive import add_derived_features


def predict_proba(model, listings):
    prepared = add_derived_features(clean(listings))
    return model.predict_proba(prepared[FEATURES])[:, 1]
