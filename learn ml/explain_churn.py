
import joblib
import shap
import numpy as np
import matplotlib.pyplot as plt

from scipy.special import expit
from ml_config import X_val

# STEP 1: Load the fitted full-feature pipeline
models = joblib.load("feature_models.pkl")
model = models["Baseline"]

# Extract pipeline components
features_step = model.named_steps["features"]
preprocessor = model.named_steps["preprocessor"]
classifier = model.named_steps["classifier"]

# STEP 2: Select validation customers to explain
customers = X_val.iloc[:200].copy()

# Apply the same transformations used during training
engineered = features_step.transform(customers)
transformed = preprocessor.transform(engineered)

if hasattr(transformed, "toarray"):
    transformed = transformed.toarray()

feature_names = preprocessor.get_feature_names_out()

# STEP 3: Explain the XGBoost model
explainer = shap.TreeExplainer(classifier)

values = explainer(transformed)

# Attach descriptive feature names
values.feature_names = list(feature_names)

# STEP 4: Global SHAP importance plot
shap.plots.bar(values, max_display=15, show=False)

plt.tight_layout()
plt.savefig(
    "shap_global_importance.png",
    dpi=150,
    bbox_inches="tight"
)
plt.show()

# STEP 5: Beeswarm plot
shap.plots.beeswarm(
    values,
    max_display=15,
    show=False
)

plt.tight_layout()
plt.savefig(
    "shap_beeswarm.png",
    dpi=150,
    bbox_inches="tight"
)
plt.show()

# STEP 6: Explain one customer
customer_index = 0

probability = model.predict_proba(
    customers.iloc[[customer_index]]
)[0, 1]

print("\nCUSTOMER EXPLANATION")
print("Predicted churn probability:", round(probability, 4))

print("\nCustomer details:")
print(customers.iloc[customer_index])

# Explain in raw model score (log-odds)
raw_score = (
    values.base_values[customer_index]
    + values.values[customer_index].sum()
)

print("\nProbability reconstructed from SHAP:")
print(round(float(expit(raw_score)), 4))

# STEP 7: Waterfall plot for one customer
shap.plots.waterfall(
    values[customer_index],
    max_display=15,
    show=False
)

plt.tight_layout()
plt.savefig(
    "shap_customer_explanation.png",
    dpi=150,
    bbox_inches="tight"
)
plt.show()

print("\nSHAP analysis completed!")
