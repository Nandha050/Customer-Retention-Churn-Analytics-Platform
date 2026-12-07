
from pydantic import BaseModel, Field


class CustomerInput(BaseModel):

    Contract: str
    tenure: int = Field(ge=0, le=72)

    InternetService: str

    MonthlyCharges: float = Field(ge=0)

    OnlineSecurity: str

    TotalCharges: float | None = Field(
        default=None,
        ge=0
    )

    MultipleLines: str

    PaymentMethod: str

    TechSupport: str

    PaperlessBilling: str


class PredictionResponse(BaseModel):

    churn_probability: float

    churn_prediction: int

    prediction_label: str

    threshold: float

    model_name: str
