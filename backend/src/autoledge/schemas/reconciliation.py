from decimal import Decimal

from pydantic import BaseModel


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
