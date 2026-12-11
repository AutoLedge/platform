import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from autoledge.models import InvoiceDirection, MatchSource, MatchStatus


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
    # The length of the suggestion list (GET .../reconciliation/suggestions).
    open_suggestions: int
    # The total of GET .../reconciliation/needs-attention.
    needs_attention: int
    # The total of GET .../discrepancies (the open ones).
    open_discrepancies: int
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


# --- suggestions and candidates ------------------------------------------------


class SuggestionInvoice(BaseModel):
    id: uuid.UUID
    invoice_number: str
    counterparty_name: str
    direction: InvoiceDirection
    currency: str
    total: Decimal
    remaining: Decimal  # total - amount_matched - amount_written_off
    issue_date: dt.date
    due_date: dt.date | None


class SuggestionTransaction(BaseModel):
    """amount keeps Plaid's sign: positive = money out, negative = in."""

    id: uuid.UUID
    date: dt.date
    amount: Decimal
    currency: str | None
    description: str
    merchant_name: str | None
    remaining: Decimal  # abs(amount) - confirmed allocations, never below 0


class SuggestionResponse(BaseModel):
    invoice: SuggestionInvoice
    transaction: SuggestionTransaction
    amount: Decimal  # what confirming would allocate
    score: int
    reasons: list[ReasonResponse]


class SuggestionPage(BaseModel):
    items: list[SuggestionResponse]
    # Pass back as ?cursor= for the next page; null = last page.
    next_cursor: str | None


class ExistingMatch(BaseModel):
    """The decision already stored for the pair."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: MatchStatus
    amount: Decimal | None


class _Candidate(BaseModel):
    score: int
    reasons: list[ReasonResponse]
    # What confirming would allocate by default; 0 for a decided pair.
    suggested_amount: Decimal
    existing_match: ExistingMatch | None


class TransactionCandidate(_Candidate):
    """A transaction that could pay the invoice."""

    transaction: SuggestionTransaction


class InvoiceCandidate(_Candidate):
    """An invoice the transaction could pay."""

    invoice: SuggestionInvoice


class TransactionCandidateList(BaseModel):
    # Best first, at most 50. Not limited to exact amounts or to suggestions.
    items: list[TransactionCandidate]


class InvoiceCandidateList(BaseModel):
    # Best first, at most 50. Not limited to exact amounts or to suggestions.
    items: list[InvoiceCandidate]


# --- needs attention -----------------------------------------------------------

NeedsAttentionReason = Literal[
    "transaction_removed",  # the bank removed the transaction
    "amount_changed",  # it is now less than what is allocated to it
    "currency_changed",  # its currency is now missing or not the invoice's
    "direction_changed",  # its sign no longer fits the invoice's direction
    "now_pending",  # it went back to pending
]


class NeedsAttentionInvoice(BaseModel):
    id: uuid.UUID
    invoice_number: str
    counterparty_name: str
    direction: InvoiceDirection
    currency: str
    total: Decimal


class NeedsAttentionTransaction(BaseModel):
    """As the bank has it now. amount keeps Plaid's sign: positive = out."""

    id: uuid.UUID
    date: dt.date
    amount: Decimal
    currency: str | None
    description: str
    merchant_name: str | None
    pending: bool
    removed_at: dt.datetime | None


class NeedsAttentionItem(BaseModel):
    """A confirmed match that stopped being true. The fix is to unmatch it
    (DELETE .../reconciliation/matches/{match_id})."""

    match_id: uuid.UUID
    amount: Decimal  # what the match allocates
    decided_at: dt.datetime
    reasons: list[NeedsAttentionReason]  # in this fixed order, never empty
    invoice: NeedsAttentionInvoice
    transaction: NeedsAttentionTransaction


class NeedsAttentionList(BaseModel):
    items: list[NeedsAttentionItem]  # newest decision first
    total: int
