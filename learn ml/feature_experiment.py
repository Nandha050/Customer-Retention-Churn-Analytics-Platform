
import pandas as pd
import joblib

from sklearn.base import clone
from sklearn.compose import (
    ColumnTransformer,
    make_column_selector
)
from sklearn.pipeline import Pipeline

from sklearn.preprocessing import (
    FunctionTransformer,
    StandardScaler,
    OneHotEncoder
)

from sklearn.impute import SimpleImputer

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

from ml_config import (
    X_train, X_val,
    y_train, y_val
)

from feature_engineering import create_features


# STEP 1: Load tuned XGBoost configuration

saved = joblib.load("tuned_xgboost.pkl")

classifier = clone(
    saved["model"].named_steps["classifier"]
)

classifier.set_params(
    n_jobs=1,
    scale_pos_weight=1.0
)


# STEP 2: Define preprocessing

def build_preprocessor():

    return ColumnTransformer([

        ("num", Pipeline([

            ("imputer", SimpleImputer(
                strategy="median"
            )),

            ("scaler", StandardScaler())

        ]), make_column_selector(
            dtype_include="number"
        )),

        ("cat", Pipeline([

            ("imputer", SimpleImputer(
                strategy="most_frequent"
            )),

            ("encoder", OneHotEncoder(
                handle_unknown="ignore"
            ))

        ]), make_column_selector(
            dtype_exclude="number"
        ))

    ])


# STEP 3: Feature configurations

experiments = {

    "Baseline": (),

    "Spending": ("spending",),

    "Services": ("services",),

    "Lifecycle": ("lifecycle",),

    "All Features": (
        "spending",
        "services",
        "lifecycle"
    )

}


# STEP 4: Cross-validation strategy

cv = StratifiedKFold(
    n_splits=5,
    shuffle=True,
    random_state=42
)

results = []
trained_models = {}
validation_predictions = {}


# STEP 5: Run experiments

for name, groups in experiments.items():

    print(f"\nTraining {name}...")

    # Feature engineering is part of the pipeline

    model = Pipeline([

        ("features", FunctionTransformer(
            create_features,
            kw_args={"groups": groups},
            validate=False
        )),

        ("preprocessor", build_preprocessor()),

        ("classifier", clone(classifier))

    ])

    # Cross-validation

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

    # Fit on complete training set

    model.fit(X_train, y_train)

    transformed = create_features(
        X_train,
        groups=groups
    )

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

    results.append({

        "Experiment": name,

        "Features": transformed.shape[1],

        "CV AUC": round(
            scores["test_auc"].mean(), 4
        ),

        "CV AP": round(
            scores["test_ap"].mean(), 4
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

    trained_models[name] = model
    validation_predictions[name] = val_prob


# STEP 6: Display results

results_df = pd.DataFrame(results)

results_df = results_df.sort_values(
    "CV AUC",
    ascending=False
)

print("\nFEATURE ENGINEERING COMPARISON")

print(results_df.to_string(index=False))


# STEP 7: Save experiment artifacts

results_df.to_csv(
    "feature_results.csv",
    index=False
)

joblib.dump(
    trained_models,
    "feature_models.pkl"
)

joblib.dump(
    validation_predictions,
    "feature_predictions.pkl"
)

print("\nFeature engineering experiment completed!")
