
import pandas as pd
import joblib

from sklearn.base import clone
from sklearn.pipeline import Pipeline

from sklearn.model_selection import (
    RandomizedSearchCV,
    StratifiedKFold
)

from sklearn.metrics import (
    roc_auc_score,
    average_precision_score,
    accuracy_score,
    precision_score,
    recall_score,
    f1_score
)

from xgboost import XGBClassifier

from ml_config import (
    X_train, X_val,
    y_train, y_val,
    preprocessor
)

# STEP 1: Create the pipeline

pipeline = Pipeline([
    ("preprocessor", clone(preprocessor)),

    ("classifier", XGBClassifier(
        objective="binary:logistic",
        eval_metric="logloss",
        random_state=42,
        n_jobs=1
    ))
])

# STEP 2: Define the search space

param_dist = {

    "classifier__n_estimators": [
        100, 200, 300, 500
    ],

    "classifier__max_depth": [
        2, 3, 4, 5
    ],

    "classifier__learning_rate": [
        0.01, 0.03, 0.05, 0.1
    ],

    "classifier__subsample": [
        0.7, 0.8, 0.9, 1.0
    ],

    "classifier__colsample_bytree": [
        0.6, 0.8, 1.0
    ],

    "classifier__min_child_weight": [
        1, 3, 5, 10
    ],

    "classifier__reg_alpha": [
        0, 0.01, 0.1, 1
    ],

    "classifier__reg_lambda": [
        0.5, 1, 3, 5, 10
    ],

    "classifier__gamma": [
        0, 0.1, 0.5
    ]
}

# STEP 3: Cross-validation strategy

cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

# STEP 4: Randomized hyperparameter search

search = RandomizedSearchCV(
    estimator=pipeline,
    param_distributions=param_dist,
    n_iter=30,
    scoring="roc_auc",
    cv=cv,
    n_jobs=-1,
    random_state=42,
    verbose=1,
    refit=True,
    return_train_score=True
)

# STEP 5: Train models

search.fit(X_train, y_train)

print("\nBEST PARAMETERS:")

for key, value in search.best_params_.items():
    print(f"{key}: {value}")

print("\nBEST CV AUC:")
print(round(search.best_score_, 4))

# STEP 6: Evaluate best model

model = search.best_estimator_

train_prob = model.predict_proba(
    X_train
)[:, 1]

val_prob = model.predict_proba(
    X_val
)[:, 1]

val_pred = (val_prob >= 0.3).astype(int)

train_auc = roc_auc_score(
    y_train, train_prob
)

val_auc = roc_auc_score(
    y_val, val_prob
)

print("\nTUNED XGBOOST RESULTS")

metrics = {
    "Train AUC": train_auc,

    "Validation AUC": val_auc,

    "AUC Gap": train_auc - val_auc,

    "Average Precision": average_precision_score(
        y_val, val_prob
    ),

    "Accuracy": accuracy_score(
        y_val, val_pred
    ),

    "Precision": precision_score(
        y_val, val_pred, zero_division=0
    ),

    "Recall": recall_score(
        y_val, val_pred
    ),

    "F1": f1_score(
        y_val, val_pred
    )
}

for name, value in metrics.items():
    print(f"{name}: {value:.4f}")

# STEP 7: Save experimental results

results = pd.DataFrame(
    search.cv_results_
).sort_values("rank_test_score")

results.to_csv(
    "xgboost_search_results.csv",
    index=False
)

print("\nTOP 5 CV RESULTS:")

print(results[[
    "rank_test_score",
    "mean_train_score",
    "mean_test_score",
    "std_test_score"
]].head(5).to_string(index=False))

# STEP 8: Save candidate model and threshold

joblib.dump({
    "model": model,
    "threshold": 0.3
}, "tuned_xgboost.pkl")

print("\nCandidate XGBoost model saved!")
