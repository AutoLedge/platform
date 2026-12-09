import datetime as dt
import enum
import uuid
from decimal import Decimal

from pydantic import BaseModel

from autoledge.services.reconciliation_queries import TransactionStatus


class ReconciliationFilter(enum.StrEnum):
    """?reconciliation= on the transaction list: a TransactionStatus, or
    `pending` (whose status is null)."""

    UNMATCHED = "unmatched"
    PARTIAL = "partial"
    MATCHED = "matched"
    NO_INVOICE_NEEDED = "no_invoice_needed"
    PENDING = "pending"


class TransactionInvoice(BaseModel):
    """An invoice this transaction pays, through one confirmed match."""

    match_id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_number: str
    counterparty_name: str
    amount: Decimal  # allocated to this invoice


class TransactionResponse(BaseModel):
    """One live bank transaction. amount keeps Plaid's sign: positive = money
    out of the account, negative = money in. Never includes Plaid's ids."""

    id: uuid.UUID
    account_id: uuid.UUID
    account_name: str
    account_mask: str | None
    amount: Decimal
    currency: str | None
    date: dt.date
    pending: bool
    description: str
    merchant_name: str | None
    category: str | None
    # Derived from the confirmed matches and the mark; null while pending.
    reconciliation_status: TransactionStatus | None
    matched_amount: Decimal  # the sum of its confirmed matches
    invoices: list[TransactionInvoice]  # its confirmed matches, oldest first
    no_invoice_marked_at: dt.datetime | None


class TransactionPage(BaseModel):
    items: list[TransactionResponse]
    # Pass back as ?cursor= for the next page; null = last page.
    next_cursor: str | None


class TransactionTabCounts(BaseModel):
    """GET /transactions/counts: how many rows each status tab would list
    with the same filters. total is every tab together (no tab applied)."""

    total: int
    unmatched: int
    partial: int
    matched: int
    no_invoice_needed: int
    pending: int
