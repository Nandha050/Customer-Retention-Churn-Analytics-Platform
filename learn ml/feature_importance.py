
import pandas as pd
import numpy as np
import joblib
import matplotlib.pyplot as plt

from sklearn.inspection import permutation_importance
from sklearn.metrics import roc_auc_score

from ml_config import X_val, y_val

# Load the trained baseline model
models = joblib.load("feature_models.pkl")
model = models["Baseline"]

# Check baseline validation performance
probabilities = model.predict_proba(X_val)[:, 1]
baseline_auc = roc_auc_score(y_val, probabilities)

print("Baseline Validation AUC:", round(baseline_auc, 4))

# Calculate permutation importance
importance = permutation_importance(
    estimator=model,
    X=X_val,
    y=y_val,
    scoring="roc_auc",
    n_repeats=10,
    random_state=42,
    n_jobs=1
)

# Create results table
results = pd.DataFrame({
    "Feature": X_val.columns,
    "Importance Mean": importance.importances_mean,
    "Importance Std": importance.importances_std
})

results = results.sort_values(
    "Importance Mean",
    ascending=False
)

print("\nPERMUTATION FEATURE IMPORTANCE")
print(results.to_string(index=False))

# Save results
results.to_csv(
    "feature_importance_results.csv",
    index=False
)

# Plot top features
top_features = results.head(15).iloc[::-1]

plt.figure(figsize=(10, 7))

plt.barh(
    top_features["Feature"],
    top_features["Importance Mean"],
    xerr=top_features["Importance Std"],
    capsize=3
)

plt.axvline(0, color="black", linewidth=0.8)

plt.xlabel("Mean ROC-AUC decrease after shuffling")
plt.ylabel("Feature")
plt.title("Top 15 Features — Permutation Importance")
plt.tight_layout()

plt.savefig(
    "feature_importance.png",
    dpi=150
)

plt.show()

print("\nFeature importance analysis completed!")
