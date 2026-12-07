
from pathlib import Path

import joblib
import pandas as pd
import matplotlib.pyplot as plt

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
    average_precision_score,
    brier_score_loss,
    log_loss,
    confusion_matrix,
    classification_report,
    ConfusionMatrixDisplay,
    RocCurveDisplay,
    PrecisionRecallDisplay
)

from ml_config import X_test, y_test


# STEP 1: Load our frozen candidate

saved = joblib.load(Path(__file__).resolve().parents[1] / "models" / "churn_candidate.pkl")

model = saved["model"]
features = saved["features"]
threshold = saved["threshold"]

print("FINAL MODEL: XGBoost")
print("Number of features:", len(features))
print("Selected threshold:", threshold)


# STEP 2: Prepare held-out test inputs

X_final = X_test[features].copy()

# Generate predicted probabilities
y_prob = model.predict_proba(X_final)[:, 1]

# Convert probabilities to class predictions
y_pred = (y_prob >= threshold).astype(int)


# STEP 3: Evaluate final model

metrics = {

    "Accuracy": accuracy_score(
        y_test, y_pred
    ),

    "Precision": precision_score(
        y_test, y_pred,
        zero_division=0
    ),

    "Recall": recall_score(
        y_test, y_pred,
        zero_division=0
    ),

    "F1": f1_score(
        y_test, y_pred,
        zero_division=0
    ),

    "ROC-AUC": roc_auc_score(
        y_test, y_prob
    ),

    "Average Precision": average_precision_score(
        y_test, y_prob
    ),

    "Brier Score": brier_score_loss(
        y_test, y_prob
    ),

    "Log Loss": log_loss(
        y_test, y_prob
    )

}

print("\nFINAL TEST RESULTS")

for name, value in metrics.items():
    print(f"{name}: {value:.4f}")


# STEP 4: Classification report

print("\nCLASSIFICATION REPORT")

print(classification_report(
    y_test,
    y_pred,
    target_names=["Stay", "Churn"],
    zero_division=0
))


# STEP 5: Confusion matrix

cm = confusion_matrix(
    y_test, y_pred,
    labels=[0, 1]
)

print("\nCONFUSION MATRIX")
print(cm)

disp = ConfusionMatrixDisplay(
    confusion_matrix=cm,
    display_labels=["Stay", "Churn"]
)

disp.plot(cmap="Blues", values_format="d")

plt.title("Final Test — Confusion Matrix")
plt.tight_layout()
plt.savefig("final_confusion_matrix.png", dpi=150)
plt.show()


# STEP 6: ROC curve

RocCurveDisplay.from_predictions(
    y_test,
    y_prob,
    name="Final XGBoost"
)

plt.title("Final Test — ROC Curve")
plt.tight_layout()
plt.savefig("final_roc_curve.png", dpi=150)
plt.show()


# STEP 7: Precision-recall curve

PrecisionRecallDisplay.from_predictions(
    y_test,
    y_prob,
    name="Final XGBoost"
)

plt.title("Final Test — Precision-Recall Curve")
plt.tight_layout()
plt.savefig("final_pr_curve.png", dpi=150)
plt.show()


# STEP 8: Save evaluation results

pd.DataFrame([
    {
        "Metric": name,
        "Value": value
    }
    for name, value in metrics.items()
]).to_csv(
    "final_test_metrics.csv",
    index=False
)

# Save predictions for auditing
prediction_results = pd.DataFrame({
    "Actual": y_test.to_numpy(),
    "Probability": y_prob,
    "Predicted": y_pred
}, index=X_test.index)

prediction_results.to_csv(
    "final_test_predictions.csv",
    index_label="DatasetRow"
)

print("\nFinal evaluation completed!")
