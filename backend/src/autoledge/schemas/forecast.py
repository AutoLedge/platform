from decimal import Decimal

from pydantic import BaseModel


class ForecastResponse(BaseModel):
    """The business's current single-currency baseline cash projection."""

    period: int
    projected_cash_position: Decimal
    currency: str


class ForecastErrorDetail(BaseModel):
    code: str
    message: str


class ForecastErrorResponse(BaseModel):
    detail: ForecastErrorDetail
