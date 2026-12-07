import hashlib
import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb

from backend.schemas import CustomerInput

MODEL_PATH = Path(os.getenv("CHURN_MODEL_PATH", Path(__file__).resolve().parents[1] / "models/churn_candidate.pkl"))
features = list(CustomerInput.model_fields)
threshold = 0.37
model = None
version = None
categories = {}

if MODEL_PATH.is_file():
    artifact = joblib.load(MODEL_PATH)
    model = artifact["model"]
    if list(artifact["features"]) != features or float(artifact["threshold"]) != threshold or list(model.classes_) != [0, 1]:
        raise RuntimeError("Unexpected churn model contract")
    version = hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest()
    preprocessing = model.steps[0][1]
    numeric = preprocessing.transformers_[0][2]
    categorical = preprocessing.transformers_[1][2]
    encoder = preprocessing.named_transformers_["cat"].named_steps["encoder"]
    categories = dict(zip(categorical, map(list, encoder.categories_), strict=True))
    attribution_columns = list(numeric) + [
        name for name in categorical for _ in categories[name]
    ]


def frame(records):
    data = pd.DataFrame(records, columns=features)
    data["TotalCharges"] = pd.to_numeric(data["TotalCharges"]).astype(float)
    return data


def probabilities(records):
    return model.predict_proba(frame(records))[:, 1]


def explain(record):
    matrix = preprocessing.transform(frame([record]))
    classifier = model.steps[-1][1]
    # XGBoost's native exact TreeSHAP returns signed log-odds contributions.
    result = classifier.get_booster().predict(
        xgb.DMatrix(matrix), pred_contribs=True,
        iteration_range=(0, getattr(classifier, "best_iteration", -1) + 1),
    )[0]
    grouped = {name: 0.0 for name in features}
    for name, contribution in zip(attribution_columns, result[:-1], strict=True):
        grouped[name] += float(contribution)
    return {
        "units": "log_odds",
        "base_value": float(result[-1]),
        "reconstructed_probability": float(1 / (1 + np.exp(-float(result.sum())))),
        "factors": [
            {"feature": name, "value": record[name], "contribution": value, "status": "model_indicator"}
            for name, value in sorted(grouped.items(), key=lambda pair: -abs(pair[1]))
        ],
    }
