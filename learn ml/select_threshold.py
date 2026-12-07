
import numpy as np
import pandas as pd
import joblib

from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.model_selection import (
    StratifiedKFold,
    cross_val_predict
)
from sklearn.metrics import (
    roc_auc_score,
    average_precision_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)

from ml_config import X_train, y_train

# Use our promising 10-feature configuration
features = [
    "Contract",
    "tenure",
    "InternetService",
    "MonthlyCharges",
    "OnlineSecurity",
    "TotalCharges",
    "MultipleLines",
    "PaymentMethod",
    "TechSupport",
    "PaperlessBilling"
]

numerical = [
    "tenure",
    "MonthlyCharges",
    "TotalCharges"
]

categorical = [
    f for f in features
    if f not in numerical
]

# Reuse tuned XGBoost hyperparameters
saved = joblib.load("tuned_xgboost.pkl")

classifier = clone(
    saved["model"].named_steps["classifier"]
)

classifier.set_params(
    scale_pos_weight=1.0,
    n_jobs=1
)

preprocessor = ColumnTransformer([
    ("num", Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler())
    ]), numerical),

    ("cat", Pipeline([
        ("imputer", SimpleImputer(
            strategy="most_frequent"
        )),
        ("encoder", OneHotEncoder(
            handle_unknown="ignore"
        ))
    ]), categorical)
])

model = Pipeline([
    ("preprocessor", preprocessor),
    ("classifier", classifier)
])

cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

# Each customer is predicted by a model
# that did not train on that customer.
oof_prob = cross_val_predict(
    model,
    X_train[features],
    y_train,
    cv=cv,
    method="predict_proba",
    n_jobs=2
)[:, 1]

print("\nOUT-OF-FOLD MODEL QUALITY")
print("ROC-AUC:", round(
    roc_auc_score(y_train, oof_prob), 4
))
print("AP:", round(
    average_precision_score(y_train, oof_prob), 4
))

# Explore thresholds
thresholds = np.arange(0.15, 0.71, 0.01)
results = []

for threshold in thresholds:
    pred = (oof_prob >= threshold).astype(int)

    results.append({
        "Threshold": round(float(threshold), 2),
        "Precision": precision_score(
            y_train, pred, zero_division=0
        ),
        "Recall": recall_score(
            y_train, pred, zero_division=0
        ),
        "F1": f1_score(
            y_train, pred, zero_division=0
        )
    })

table = pd.DataFrame(results)
table = table.sort_values(
    "F1",
    ascending=False
)

print("\nTOP 10 THRESHOLDS")
print(table.head(10).round(4).to_string(index=False))

best_threshold = float(
    table.iloc[0]["Threshold"]
)

print("\nSELECTED THRESHOLD:", best_threshold)

best_pred = (
    oof_prob >= best_threshold
).astype(int)

print("\nOUT-OF-FOLD CONFUSION MATRIX")
print(confusion_matrix(y_train, best_pred))

# Fit the deployment candidate on training data
model.fit(X_train[features], y_train)

joblib.dump({
    "model": model,
    "features": features,
    "threshold": best_threshold
}, "churn_candidate.pkl")

table.to_csv(
    "threshold_selection_results.csv",
    index=False
)

print("\nCandidate model and threshold saved!")
