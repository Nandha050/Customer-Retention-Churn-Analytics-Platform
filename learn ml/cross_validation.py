
import pandas as pd

from sklearn.model_selection import (
    StratifiedKFold,
    cross_validate
)
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier

from ml_config import (
    X_train,
    y_train,
    preprocessor
)

# 5-fold stratified cross-validation
cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

depth_values = [3, 5, 8, 12, 16, None]

results = []

for depth in depth_values:

    model = Pipeline([
        ("preprocessor", preprocessor),
        ("classifier", RandomForestClassifier(
            n_estimators=100,
            max_depth=depth,
            min_samples_leaf=5,
            random_state=42,
            n_jobs=-1
        ))
    ])

    scores = cross_validate(
        model,
        X_train,
        y_train,
        cv=cv,
        scoring={
            "roc_auc": "roc_auc",
            "f1": "f1",
            "recall": "recall"
        },
        n_jobs=-1
    )

    results.append({
        "Max Depth": str(depth),
        "Mean AUC": round(
            scores["test_roc_auc"].mean(), 4
        ),
        "AUC Std": round(
            scores["test_roc_auc"].std(), 4
        ),
        "Mean F1": round(
            scores["test_f1"].mean(), 4
        ),
        "Mean Recall": round(
            scores["test_recall"].mean(), 4
        )
    })

results_df = pd.DataFrame(results)

print("\n5-FOLD CROSS-VALIDATION RESULTS")
print(results_df.to_string(index=False))
