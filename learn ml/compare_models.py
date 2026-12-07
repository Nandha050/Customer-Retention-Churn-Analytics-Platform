
import pandas as pd

from sklearn.model_selection import train_test_split
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer

from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score
)

# Load data
df = pd.read_csv("data/Telco-Customer-Churn.csv")

df["TotalCharges"] = pd.to_numeric(
    df["TotalCharges"], errors="coerce"
)

X = df.drop(columns=["customerID", "Churn"])
y = df["Churn"].map({"No": 0, "Yes": 1})

# Same data splitting strategy as before
X_train, X_temp, y_train, y_temp = train_test_split(
    X, y,
    test_size=0.30,
    random_state=42,
    stratify=y
)

X_val, X_test, y_val, y_test = train_test_split(
    X_temp, y_temp,
    test_size=0.50,
    random_state=42,
    stratify=y_temp
)

numerical_features = [
    "tenure", "MonthlyCharges", "TotalCharges"
]

categorical_features = [
    col for col in X.columns
    if col not in numerical_features
]

preprocessor = ColumnTransformer([
    ("num", Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler())
    ]), numerical_features),

    ("cat", Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("encoder", OneHotEncoder(handle_unknown="ignore"))
    ]), categorical_features)
])

# Different algorithms
algorithms = {
    "Logistic Regression": LogisticRegression(
        max_iter=1000
    ),

    "Decision Tree": DecisionTreeClassifier(
        max_depth=5,
        random_state=42
    ),

    "Random Forest": RandomForestClassifier(
        n_estimators=100,
        max_depth=8,
        random_state=42
    )
}

results = []

for name, classifier in algorithms.items():

    model = Pipeline([
        ("preprocessor", preprocessor),
        ("classifier", classifier)
    ])

    # Train only on training data
    model.fit(X_train, y_train)

    # Validation predictions
    y_prob = model.predict_proba(X_val)[:, 1]

    # Compare all models at the same threshold
    y_pred = (y_prob >= 0.3).astype(int)

    # Training metric for overfitting comparison
    train_auc = roc_auc_score(
        y_train,
        model.predict_proba(X_train)[:, 1]
    )

    results.append({
        "Model": name,
        "Train AUC": round(train_auc, 4),
        "Val AUC": round(
            roc_auc_score(y_val, y_prob), 4
        ),
        "Accuracy": round(
            accuracy_score(y_val, y_pred), 4
        ),
        "Precision": round(
            precision_score(y_val, y_pred), 4
        ),
        "Recall": round(
            recall_score(y_val, y_pred), 4
        ),
        "F1": round(
            f1_score(y_val, y_pred), 4
        )
    })

results_df = pd.DataFrame(results)

print("\nMODEL COMPARISON (THRESHOLD = 0.3)")
print(results_df.to_string(index=False))
