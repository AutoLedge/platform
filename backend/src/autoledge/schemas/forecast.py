from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class DailyForecastPoint(BaseModel):
    """The projected cash balance at one date in the selected horizon."""

    date: date
    projected_cash_position: Decimal


class ForecastResponse(BaseModel):
    """The business's current single-currency baseline cash projection."""

    period: int
    projected_cash_position: Decimal
    currency: str
    daily_projections: list[DailyForecastPoint]
    # How the projection was made: "lightgbm" (default) or "straight_line".
    method: str


class ForecastErrorDetail(BaseModel):
    code: str
    message: str


class ForecastErrorResponse(BaseModel):
    detail: ForecastErrorDetail
