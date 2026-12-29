"""Pydantic v2 request and response schemas matching docs/api/openapi.ml.yaml.

Thesis reference: Chapter 3, Table 3.8 (/extract, /forecast, /health) and Section 3.6.1/3.6.2.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

EntityType = Literal["ITEM", "QTY", "UNIT", "PRICE", "AMOUNT"]
ForecastMethod = Literal[
    "expected_weekly",
    "average_to_date",
    "seasonal_naive",
    "lightgbm",
    "prophet",
    "needs_more_sales",
]


class ExtractRequest(BaseModel):
    """Input note text for AfroXLMR token classification (Table 3.8)."""

    text: str = Field(..., min_length=1, max_length=1000)


class Span(BaseModel):
    """Single labelled entity span with half-open character offsets."""

    type: EntityType
    text: str
    start: int
    end: int


class ExtractResponse(BaseModel):
    """Labelled spans and loaded model version returned by POST /extract."""

    spans: list[Span]
    model_version: str


class SalesSeries(BaseModel):
    """Zero-filled daily sales history in base units for one product (thesis 3.5.1, 3.6.1)."""

    product_id: int
    dates: list[date]
    units: list[float]
    expected_weekly_sales: float | None = None


class ForecastRequest(BaseModel):
    """Batch daily forecast request for one shop's products (Table 3.8)."""

    horizon: int = Field(..., ge=1, le=60)
    series: list[SalesSeries]


class ProductForecast(BaseModel):
    """Daily forecast values and cold-start / model stage for one product."""

    product_id: int
    values: list[float]
    method: ForecastMethod
    limited_history: bool = False


class ForecastResponse(BaseModel):
    """Batch forecast response returned by POST /forecast."""

    model_version: str
    forecasts: list[ProductForecast]


class Health(BaseModel):
    """Service liveness and loaded model versions (TR9)."""

    status: str = "ok"
    models: dict[str, str] = Field(default_factory=dict)
