from pathlib import Path

import pandas as pd

from pet_adoption.data.clean import add_target, clean
from pet_adoption.data.extract import load_listings
from pet_adoption.features.derive import add_derived_features

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "data" / "raw" / "pets_adoption_br.csv"
FIXTURES = Path(__file__).parent / "fixtures"


def test_clean_data_matches_notebook():
    listings = load_listings(DATA_PATH)
    data = add_derived_features(clean(add_target(listings)))

    expected = pd.read_csv(FIXTURES / "clean_data.csv")
    pd.testing.assert_frame_equal(data, expected, check_dtype=False)
