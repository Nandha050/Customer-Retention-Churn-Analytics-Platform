
import pandas as pd
import joblib

from collections import Counter

from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import (
    StandardScaler,
    OneHotEncoder,
    OrdinalEncoder
)
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline

from sklearn.model_selection import (
    StratifiedKFold,
    cross_validate
)

from sklearn.metrics import (
    roc_auc_score,
    average_precision_score,
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    brier_score_loss
)

from imblearn.pipeline import Pipeline as ImbPipeline

from imblearn.over_sampling import (
    RandomOverSampler,
    SMOTENC
)

from imblearn.under_sampling import (
    RandomUnderSampler
)

from ml_config import (
    X_train, X_val,
    y_train, y_val,
    numerical_features,
    categorical_features,
    preprocessor
)


# STEP 1: Load tuned XGBoost configuration

saved = joblib.load("tuned_xgboost.pkl")

base_classifier = clone(
    saved["model"].named_steps["classifier"]
)

base_classifier.set_params(n_jobs=1)


# STEP 2: Inspect class distribution

counts = Counter(y_train)

class_ratio = counts[0] / counts[1]

print("Training distribution:", counts)
print("Class ratio:", round(class_ratio, 4))


# STEP 3: Prepare SMOTENC preprocessing

# Convert categorical features into integer IDs
# before applying SMOTENC.

before_smote = ColumnTransformer([

    ("num", Pipeline([
        ("imputer", SimpleImputer(
            strategy="median"
        )),
        ("scaler", StandardScaler())
    ]), numerical_features),

    ("cat", Pipeline([
        ("imputer", SimpleImputer(
            strategy="most_frequent"
        )),
        ("encoder", OrdinalEncoder(
            handle_unknown="use_encoded_value",
            unknown_value=-1
        ))
    ]), categorical_features)

])

# ColumnTransformer places numerical
# columns first, followed by categorical columns.

num_indices = list(
    range(len(numerical_features))
)

cat_indices = list(range(
    len(numerical_features),
    len(numerical_features)
    + len(categorical_features)
))

# Convert categorical IDs into one-hot
# representations AFTER synthetic sampling.

after_smote = ColumnTransformer([

    ("num", "passthrough", num_indices),

    ("cat", OneHotEncoder(
        handle_unknown="ignore"
    ), cat_indices)

])


# STEP 4: Define imbalance techniques

models = {

    "Baseline": Pipeline([
        ("preprocessor", clone(preprocessor)),
        ("classifier", clone(
            base_classifier
        ).set_params(scale_pos_weight=1.0))
    ]),

    "Weight 1.5": Pipeline([
        ("preprocessor", clone(preprocessor)),
        ("classifier", clone(
            base_classifier
        ).set_params(scale_pos_weight=1.5))
    ]),

    "Balanced Weight": Pipeline([
        ("preprocessor", clone(preprocessor)),
        ("classifier", clone(
            base_classifier
        ).set_params(scale_pos_weight=class_ratio))
    ]),

    "Random Oversampling": ImbPipeline([
        ("preprocessor", clone(preprocessor)),
        ("sampler", RandomOverSampler(
            random_state=42
        )),
        ("classifier", clone(
            base_classifier
        ).set_params(scale_pos_weight=1.0))
    ]),

    "Random Undersampling": ImbPipeline([
        ("preprocessor", clone(preprocessor)),
        ("sampler", RandomUnderSampler(
            random_state=42
        )),
        ("classifier", clone(
            base_classifier
        ).set_params(scale_pos_weight=1.0))
    ]),

    "SMOTENC": ImbPipeline([
        ("before_smote", before_smote),

        ("sampler", SMOTENC(
            categorical_features=cat_indices,
            random_state=42,
            k_neighbors=5
        )),

        ("after_smote", after_smote),

        ("classifier", clone(
            base_classifier
        ).set_params(scale_pos_weight=1.0))
    ])
}


# STEP 5: Cross-validation

cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

results = []
predictions = {}


# STEP 6: Run all experiments

for name, model in models.items():

    print(f"\nTraining {name}...")

    scores = cross_validate(
        model,
        X_train,
        y_train,
        cv=cv,
        scoring={
            "auc": "roc_auc",
            "ap": "average_precision"
        },
        n_jobs=-1
    )

    # Train on the complete training set
    model.fit(X_train, y_train)

    # Predict validation probabilities
    val_prob = model.predict_proba(
        X_val
    )[:, 1]

    predictions[name] = val_prob

    # Use the same threshold for this experiment
    val_pred = (val_prob >= 0.3).astype(int)

    results.append({

        "Method": name,

        "CV AUC": round(
            scores["test_auc"].mean(), 4
        ),

        "CV AP": round(
            scores["test_ap"].mean(), 4
        ),

        "Val AUC": round(
            roc_auc_score(
                y_val, val_prob
            ), 4
        ),

        "Val AP": round(
            average_precision_score(
                y_val, val_prob
            ), 4
        ),

        "Accuracy": round(
            accuracy_score(
                y_val, val_pred
            ), 4
        ),

        "Precision": round(
            precision_score(
                y_val, val_pred,
                zero_division=0
            ), 4
        ),

        "Recall": round(
            recall_score(
                y_val, val_pred
            ), 4
        ),

        "F1": round(
            f1_score(
                y_val, val_pred
            ), 4
        ),

        "Brier": round(
            brier_score_loss(
                y_val, val_prob
            ), 4
        )

    })


# STEP 7: Display and save results

results_df = pd.DataFrame(results)

results_df = results_df.sort_values(
    "Val AP",
    ascending=False
)

print("\nCLASS IMBALANCE COMPARISON")
print(results_df.to_string(index=False))

results_df.to_csv(
    "imbalance_results.csv",
    index=False
)

joblib.dump(
    predictions,
    "imbalance_predictions.pkl"
)

print("\nExperiment results saved!")
