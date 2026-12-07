
import pandas as pd
import joblib

from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.model_selection import (
    StratifiedKFold,
    cross_validate
)

from ml_config import (
    X_train,
    y_train
)

# Load our tuned classifier
saved = joblib.load("tuned_xgboost.pkl")

base_classifier = clone(
    saved["model"].named_steps["classifier"]
)

base_classifier.set_params(
    n_jobs=1,
    scale_pos_weight=1.0
)

# Define feature configurations
feature_sets = {

    "Full Model": list(X_train.columns),

    "Reduced Model": [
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
    ],

    "Compact Model": [
        "Contract",
        "tenure",
        "InternetService",
        "MonthlyCharges",
        "OnlineSecurity",
        "TotalCharges"
    ],

    "Minimal Model": [
        "Contract",
        "tenure",
        "InternetService"
    ]
}

numerical_columns = [
    "tenure",
    "MonthlyCharges",
    "TotalCharges"
]

def build_preprocessor(columns):

    num = [
        col for col in columns
        if col in numerical_columns
    ]

    cat = [
        col for col in columns
        if col not in numerical_columns
    ]

    return ColumnTransformer([

        ("num", Pipeline([
            ("imputer", SimpleImputer(
                strategy="median"
            )),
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


cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

results = []

for name, columns in feature_sets.items():

    print(f"\nEvaluating {name}...")

    model = Pipeline([
        ("preprocessor", build_preprocessor(columns)),
        ("classifier", clone(base_classifier))
    ])

    scores = cross_validate(
        model,
        X_train[columns],
        y_train,
        cv=cv,
        scoring={
            "auc": "roc_auc",
            "ap": "average_precision"
        },
        n_jobs=-1
    )

    results.append({
        "Model": name,
        "Features": len(columns),
        "CV AUC": round(
            scores["test_auc"].mean(), 4
        ),
        "AUC Std": round(
            scores["test_auc"].std(), 4
        ),
        "CV AP": round(
            scores["test_ap"].mean(), 4
        )
    })

results_df = pd.DataFrame(results)

results_df = results_df.sort_values(
    "CV AUC",
    ascending=False
)

print("\nFEATURE SELECTION COMPARISON")
print(results_df.to_string(index=False))

results_df.to_csv(
    "feature_selection_results.csv",
    index=False
)

print("\nExperiment completed!")
