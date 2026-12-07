
import pandas as pd

from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.model_selection import (
    StratifiedKFold,
    cross_validate
)

from sklearn.linear_model import LogisticRegression

from sklearn.ensemble import (
    RandomForestClassifier,
    GradientBoostingClassifier
)

from xgboost import XGBClassifier

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
    average_precision_score
)

from ml_config import (
    X_train, X_val,
    y_train, y_val,
    preprocessor
)

# STEP 1: Cross-validation strategy

cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

# STEP 2: Define algorithms

algorithms = {

    "Logistic Regression": LogisticRegression(
        max_iter=1000
    ),

    "Tuned Random Forest": RandomForestClassifier(
        n_estimators=200,
        max_depth=12,
        min_samples_leaf=10,
        random_state=42,
        n_jobs=1
    ),

    "Gradient Boosting": GradientBoostingClassifier(
        n_estimators=200,
        learning_rate=0.05,
        max_depth=3,
        random_state=42
    ),

    "XGBoost": XGBClassifier(
        n_estimators=200,
        max_depth=3,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=0.1,
        reg_lambda=1.0,
        eval_metric="logloss",
        random_state=42,
        n_jobs=1
    )
}

results = []

# STEP 3: Train and evaluate each model

for name, classifier in algorithms.items():

    print(f"\nTraining {name}...")

    model = Pipeline([
        ("preprocessor", clone(preprocessor)),
        ("classifier", classifier)
    ])

    # Perform cross-validation
    scores = cross_validate(
        model,
        X_train,
        y_train,
        cv=cv,
        scoring={
            "roc_auc": "roc_auc",
            "ap": "average_precision"
        },
        n_jobs=-1
    )

    # Train on full training set
    model.fit(X_train, y_train)

    # Predict training probabilities
    train_prob = model.predict_proba(
        X_train
    )[:, 1]

    # Predict validation probabilities
    val_prob = model.predict_proba(
        X_val
    )[:, 1]

    # Classification threshold
    val_pred = (val_prob >= 0.3).astype(int)

    train_auc = roc_auc_score(
        y_train, train_prob
    )

    val_auc = roc_auc_score(
        y_val, val_prob
    )

    results.append({

        "Model": name,

        "CV AUC": round(
            scores["test_roc_auc"].mean(), 4
        ),

        "CV Std": round(
            scores["test_roc_auc"].std(), 4
        ),

        "Train AUC": round(train_auc, 4),

        "Val AUC": round(val_auc, 4),

        "AUC Gap": round(
            train_auc - val_auc, 4
        ),

        "Val AP": round(
            average_precision_score(
                y_val, val_prob
            ), 4
        ),

        "Accuracy": round(
            accuracy_score(y_val, val_pred), 4
        ),

        "Precision": round(
            precision_score(
                y_val, val_pred,
                zero_division=0
            ), 4
        ),

        "Recall": round(
            recall_score(y_val, val_pred), 4
        ),

        "F1": round(
            f1_score(y_val, val_pred), 4
        )
    })

# STEP 4: Display results

results_df = pd.DataFrame(results)

results_df = results_df.sort_values(
    "CV AUC",
    ascending=False
)

print("\nFINAL MODEL COMPARISON")
print(results_df.to_string(index=False))

# Save experiment results
results_df.to_csv(
    "boosting_comparison.csv",
    index=False
)
