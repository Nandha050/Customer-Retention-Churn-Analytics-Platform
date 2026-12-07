
import pandas as pd
import joblib
import matplotlib.pyplot as plt

from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.calibration import (
    CalibratedClassifierCV,
    calibration_curve
)
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import (
    roc_auc_score,
    average_precision_score,
    brier_score_loss,
    log_loss,
    precision_score,
    recall_score,
    f1_score
)

from ml_config import (
    X_train, X_val, y_train, y_val
)

# Load tuned XGBoost classifier
saved = joblib.load("tuned_xgboost.pkl")

classifier = clone(
    saved["model"].named_steps["classifier"]
)

classifier.set_params(
    n_jobs=1,
    scale_pos_weight=1.0
)

feature_sets = {
    "Full": list(X_train.columns),

    "Reduced": [
        "Contract", "tenure",
        "InternetService", "MonthlyCharges",
        "OnlineSecurity", "TotalCharges",
        "MultipleLines", "PaymentMethod",
        "TechSupport", "PaperlessBilling"
    ]
}

numeric_cols = [
    "tenure", "MonthlyCharges", "TotalCharges"
]

def make_model(columns):
    num = [c for c in columns if c in numeric_cols]
    cat = [c for c in columns if c not in numeric_cols]

    preprocessing = ColumnTransformer([
        ("num", Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler())
        ]), num),

        ("cat", Pipeline([
            ("imputer", SimpleImputer(
                strategy="most_frequent"
            )),
            ("encoder", OneHotEncoder(
                handle_unknown="ignore"
            ))
        ]), cat)
    ])

    return Pipeline([
        ("preprocessor", preprocessing),
        ("classifier", clone(classifier))
    ])


cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

results = []

plt.figure(figsize=(8, 7))

plt.plot(
    [0, 1], [0, 1],
    "--", color="black",
    label="Perfect calibration"
)

for feature_name, columns in feature_sets.items():

    for method in ["Raw", "Sigmoid", "Isotonic"]:

        print(f"Evaluating {feature_name} - {method}")

        base_model = make_model(columns)

        if method == "Raw":
            model = base_model
        else:
            model = CalibratedClassifierCV(
                estimator=base_model,
                method=method.lower(),
                cv=cv,
                ensemble=True,
                n_jobs=2
            )

        # Calibration and fitting use training data
        model.fit(X_train[columns], y_train)

        # Evaluate on validation data
        probabilities = model.predict_proba(
            X_val[columns]
        )[:, 1]

        predictions = (
            probabilities >= 0.3
        ).astype(int)

        results.append({
            "Features": feature_name,
            "Method": method,

            "AUC": roc_auc_score(
                y_val, probabilities
            ),

            "AP": average_precision_score(
                y_val, probabilities
            ),

            "Brier": brier_score_loss(
                y_val, probabilities
            ),

            "LogLoss": log_loss(
                y_val, probabilities
            ),

            "Precision": precision_score(
                y_val, predictions,
                zero_division=0
            ),

            "Recall": recall_score(
                y_val, predictions
            ),

            "F1": f1_score(
                y_val, predictions
            )
        })

        observed, predicted = calibration_curve(
            y_val,
            probabilities,
            n_bins=8,
            strategy="quantile"
        )

        plt.plot(
            predicted,
            observed,
            marker="o",
            label=f"{feature_name}-{method}"
        )

plt.xlabel("Mean predicted churn probability")
plt.ylabel("Observed churn frequency")
plt.title("Churn Model Calibration Curves")
plt.legend()
plt.grid(alpha=0.3)
plt.tight_layout()

plt.savefig("calibration_curves.png", dpi=150)
plt.show()

results_df = pd.DataFrame(results)

print("\nPROBABILITY CALIBRATION COMPARISON")
print(results_df.round(4).to_string(index=False))

results_df.to_csv(
    "calibration_results.csv",
    index=False
)

print("\nCalibration experiment completed!")
