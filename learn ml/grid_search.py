
import pandas as pd
from sklearn.pipeline import Pipeline
from sklearn.model_selection import (
    GridSearchCV,
    StratifiedKFold
)
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    roc_auc_score,
    precision_score,
    recall_score,
    f1_score
)
from ml_config import (
    X_train, X_val,
    y_train, y_val,
    preprocessor
)

# Create model pipeline
pipeline = Pipeline([
    ("preprocessor", preprocessor),
    ("classifier", RandomForestClassifier(
        random_state=42,
        n_jobs=1
    ))
])

# Parameters to tune
param_grid = {
    "classifier__n_estimators": [100, 200],
    "classifier__max_depth": [5, 8, 12],
    "classifier__min_samples_leaf": [2, 5, 10]
}

# Cross-validation strategy
cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

# Automatically test combinations
grid_search = GridSearchCV(
    estimator=pipeline,
    param_grid=param_grid,
    scoring="roc_auc",
    cv=cv,
    n_jobs=-1,
    refit=True,
    verbose=1
)

grid_search.fit(X_train, y_train)

# Best parameters
print("\nBEST PARAMETERS:")
print(grid_search.best_params_)

print("\nBEST CROSS-VALIDATION AUC:")
print(round(grid_search.best_score_, 4))

# Evaluate on untouched validation set
best_model = grid_search.best_estimator_

val_prob = best_model.predict_proba(X_val)[:, 1]
val_pred = (val_prob >= 0.3).astype(int)

print("\nVALIDATION RESULTS:")
print("ROC-AUC:", round(
    roc_auc_score(y_val, val_prob), 4
))
print("Precision:", round(
    precision_score(y_val, val_pred), 4
))
print("Recall:", round(
    recall_score(y_val, val_pred), 4
))
print("F1:", round(
    f1_score(y_val, val_pred), 4
))

# Save a table of all combinations
results = pd.DataFrame(grid_search.cv_results_)

results = results[[
    "param_classifier__n_estimators",
    "param_classifier__max_depth",
    "param_classifier__min_samples_leaf",
    "mean_test_score",
    "std_test_score",
    "rank_test_score"
]]

results = results.sort_values("rank_test_score")
results.to_csv("grid_search_results.csv", index=False)

print("\nTOP 5 COMBINATIONS:")
print(results.head(5).to_string(index=False))
