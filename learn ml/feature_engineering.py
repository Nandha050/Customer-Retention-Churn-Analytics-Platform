import numpy as np
import pandas as pd


def create_features(X, groups=("spending", "services", "lifecycle")):

    df = X.copy()

    df["TotalCharges"] = pd.to_numeric(
        df["TotalCharges"],
        errors="coerce"
    )

    # GROUP 1: Spending behavior
    if "spending" in groups:

        # Avoid division by zero
        safe_tenure = df["tenure"].replace(0, np.nan)

        df["AverageCharges"] = (
            df["TotalCharges"] / safe_tenure
        )

        df["ChargeDifference"] = (
            df["MonthlyCharges"]
            - df["AverageCharges"]
        )

        df["LogTotalCharges"] = np.log1p(
            df["TotalCharges"].clip(lower=0)
        )

    # GROUP 2: Service usage
    if "services" in groups:

        service_columns = [
            "PhoneService",
            "MultipleLines",
            "OnlineSecurity",
            "OnlineBackup",
            "DeviceProtection",
            "TechSupport",
            "StreamingTV",
            "StreamingMovies"
        ]

        df["TotalServices"] = (
            df[service_columns]
            .eq("Yes")
            .sum(axis=1)
        )

        df["HasSecurityAndSupport"] = (
            (df["OnlineSecurity"] == "Yes") &
            (df["TechSupport"] == "Yes")
        ).astype(int)

        df["HasAutoPayment"] = (
            df["PaymentMethod"].isin([
                "Bank transfer (automatic)",
                "Credit card (automatic)"
            ])
        ).astype(int)

    # GROUP 3: Customer lifecycle
    if "lifecycle" in groups:

        df["TenureGroup"] = pd.cut(
            df["tenure"],
            bins=[-np.inf, 6, 12, 24, np.inf],
            labels=[
                "New",
                "Early",
                "Established",
                "Long-term"
            ]
        ).astype(object)

        df["IsNewMonthlyCustomer"] = (
            (df["tenure"] <= 12) &
            (df["Contract"] == "Month-to-month")
        ).astype(int)

    return df