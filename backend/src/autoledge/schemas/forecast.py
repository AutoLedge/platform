from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class DailyForecastPoint(BaseModel):
    date: date
    projected_cash_position: Decimal


class ForecastResponse(BaseModel):
    """The business's current single-currency baseline cash projection."""

    period: int
    projected_cash_position: Decimal
    currency: str
    daily_projections: list[DailyForecastPoint]
    method: str


class ForecastErrorDetail(BaseModel):
    code: str
    message: str


class ForecastErrorResponse(BaseModel):
    detail: ForecastErrorDetail
