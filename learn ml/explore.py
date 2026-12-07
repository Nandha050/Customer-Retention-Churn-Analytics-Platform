
import pandas as pd

# Load our historical customer dataset
df = pd.read_csv("data/Telco-Customer-Churn.csv")

# Number of rows and columns
print("Dataset shape:", df.shape)

# Inspect the first 5 customer records
print("\nFirst five rows:")
print(df.head())

# Understand feature types
print("\nColumn information:")
df.info()

# Count churned and retained customers
print("\nChurn distribution:")
print(df["Churn"].value_counts())

# Calculate churn percentages
print("\nChurn percentages:")
print(df["Churn"].value_counts(normalize=True) * 100)

# Discover hidden missing values
print("\nBlank TotalCharges:")
print(df["TotalCharges"].astype(str).str.strip().eq("").sum())

# Compare average charges by churn
print("\nAverage monthly charges:")
print(df.groupby("Churn")["MonthlyCharges"].mean())

# Compare churn proportions across contract types
print("\nChurn percentage by contract:")
print(pd.crosstab(
    df["Contract"],
    df["Churn"],
    normalize="index"
) * 100)
