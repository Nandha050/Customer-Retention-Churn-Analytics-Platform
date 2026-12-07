
import pandas as pd

# 1. Load the dataset
df = pd.read_csv("data/Telco-Customer-Churn.csv")

# 2. Convert TotalCharges into numeric values
df["TotalCharges"] = pd.to_numeric(
    df["TotalCharges"],
    errors="coerce"
)

# 3. Inspect missing values
print("Missing values by column:")
print(df.isnull().sum())

# 4. Inspect customers with missing TotalCharges
missing_rows = df[df["TotalCharges"].isna()]

print("\nRows with missing TotalCharges:")
print(missing_rows[
    ["customerID", "tenure",
     "MonthlyCharges", "TotalCharges"]
])

# 5. Convert our target into binary numbers
df["Churn"] = df["Churn"].map({
    "No": 0,
    "Yes": 1
})

print("\nTarget distribution:")
print(df["Churn"].value_counts())

# 6. Inspect updated column types
print("\nUpdated data types:")
print(df[["TotalCharges", "Churn"]].dtypes)
