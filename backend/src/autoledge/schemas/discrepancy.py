import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from autoledge.models import ResolutionAction
from autoledge.schemas.reconciliation import SuggestionInvoice, SuggestionTransaction

DiscrepancyKind = Literal[
    "short_paid",
    "overpaid",
    "overdue_unpaid",
    "duplicate_invoice",
    "duplicate_payment",
    "unusual_transaction",
]
Severity = Literal["high", "medium", "low"]


class DiscrepancyResponse(BaseModel):
    """One open discrepancy and the numbers behind it. amount is the gap the
    flag is about (always > 0); days is set for overdue_unpaid only."""

    key: str
    kind: DiscrepancyKind
    severity: Severity
    amount: Decimal
    currency: str | None
    days: int | None
    detail: str
    invoices: list[SuggestionInvoice]
    transactions: list[SuggestionTransaction]
    # What it may be resolved with; dismiss (with a note) is always allowed.
    actions: list[ResolutionAction]


class DiscrepancyList(BaseModel):
    items: list[DiscrepancyResponse]  # most severe first
    total: int
    by_severity: dict[Severity, int]  # before the filters


class ResolveRequest(BaseModel):
    action: ResolutionAction
    note: str | None = Field(default=None, max_length=500)
    # Write-offs only: how much to write off (by default all that is left).
    amount: Decimal | None = Field(default=None, max_digits=19, decimal_places=4)


class ResolutionResponse(BaseModel):
    key: str
    kind: DiscrepancyKind
    action: ResolutionAction
    amount: Decimal
    currency: str | None
    invoice_id: uuid.UUID | None
    note: str | None
    resolved_by: uuid.UUID | None
    resolved_by_name: str | None
    resolved_at: dt.datetime


class ResolutionList(BaseModel):
    items: list[ResolutionResponse]  # newest first
