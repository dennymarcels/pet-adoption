from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from pet_adoption.features.columns import FEATURES, TARGET


def evaluate(model, test_data):
    probabilities = model.predict_proba(test_data[FEATURES])[:, 1]
    return {
        "roc_auc": roc_auc_score(test_data[TARGET], probabilities),
        "average_precision": average_precision_score(test_data[TARGET], probabilities),
        "brier": brier_score_loss(test_data[TARGET], probabilities),
    }
