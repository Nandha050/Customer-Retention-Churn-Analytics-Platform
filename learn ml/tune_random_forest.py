
import pandas as pd

from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    roc_auc_score,
    f1_score,
    recall_score
)

from ml_config import (
    X_train, X_val,
    y_train, y_val,
    preprocessor
)

results = []

depth_values = [3, 5, 8, 12, 16, None]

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

    model.fit(X_train, y_train)

    train_prob = model.predict_proba(X_train)[:, 1]
    val_prob = model.predict_proba(X_val)[:, 1]

    val_pred = (val_prob >= 0.3).astype(int)

    train_auc = roc_auc_score(y_train, train_prob)
    val_auc = roc_auc_score(y_val, val_prob)

    results.append({
        "Max Depth": str(depth),
        "Train AUC": round(train_auc, 4),
        "Val AUC": round(val_auc, 4),
        "AUC Gap": round(train_auc - val_auc, 4),
        "Recall": round(
            recall_score(y_val, val_pred), 4
        ),
        "F1": round(
            f1_score(y_val, val_pred), 4
        )
    })

results_df = pd.DataFrame(results)

print("\nRANDOM FOREST DEPTH EXPERIMENT")
print(results_df.to_string(index=False))
