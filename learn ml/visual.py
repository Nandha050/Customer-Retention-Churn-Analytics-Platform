
import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_csv("data/Telco-Customer-Churn.csv")

# Calculate churn rate for each contract type
contract_churn = (
    df.groupby("Contract")["Churn"]
    .apply(lambda x: (x == "Yes").mean() * 100)
)

# Create our first chart
contract_churn.plot(
    kind="bar",
    color="steelblue",
    figsize=(8, 5)
)

plt.title("Churn Rate by Contract Type")
plt.xlabel("Contract Type")
plt.ylabel("Churn Rate (%)")
plt.xticks(rotation=0)
plt.ylim(0, 50)
plt.tight_layout()

plt.show()
