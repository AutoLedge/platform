import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from autoledge.models import MatchSource, MatchStatus


class CurrencyAmounts(BaseModel):
    """What is still open in one currency. Money keeps the columns' exact
    Decimal, like every other money field."""

    currency: str
    # sum(total - amount_matched) of the payable invoices not fully matched
    payables_outstanding: Decimal
    # the same for receivable invoices
    receivables_outstanding: Decimal
    # sum(abs(amount) - confirmed allocations) of posted, live, unmarked
    # money-out transactions (amount > 0)
    unmatched_money_out: Decimal
    # the same for money in (amount < 0)
    unmatched_money_in: Decimal


class InvoiceCounts(BaseModel):
    total: int
    unmatched: int
    partial: int
    matched: int
    overdue: int  # due before today (UTC) and not fully matched
    payable: int
    receivable: int


class TransactionCounts(BaseModel):
    """Live transactions only, by derived reconciliation status."""

    unmatched: int
    partial: int
    matched: int
    no_invoice_needed: int
    pending: int


class ReconciliationSummary(BaseModel):
    invoices: InvoiceCounts
    transactions: TransactionCounts
    # One entry per currency with an amount above 0, sorted by currency.
    amounts: list[CurrencyAmounts]


# --- decisions ---------------------------------------------------------------


class MatchCreate(BaseModel):
    """A member's decision about one pair. Whatever `source` says, the server
    computes the score and reasons itself."""

    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    transaction_id: uuid.UUID
    decision: MatchStatus
    # Confirmed only. Null: as much as both the invoice and the transaction
    # have left. At most 2 decimal places and 15 digits; above 0 is checked
    # with the other allocation rules.
    amount: Annotated[Decimal, Field(max_digits=15, decimal_places=2)] | None = None
    source: MatchSource = MatchSource.MANUAL


class ReasonResponse(BaseModel):
    code: str
    points: int
    detail: str  # plain English for a bookkeeper


class MatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    transaction_id: uuid.UUID
    amount: Decimal | None  # null for a rejection
    status: MatchStatus
    source: MatchSource
    score: int | None  # 0..100, when it was decided
    reasons: list[ReasonResponse] | None
    decided_by: uuid.UUID | None
    decided_at: dt.datetime
