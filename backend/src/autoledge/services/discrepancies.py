"""Discrepancy detection, pure half: no database, no clock, no logging.

Each detector takes the reconciliation engine's plain views (and `today`
where time matters) and returns the discrepancies it finds, with the numbers
behind each one so a member can judge it before resolving it. The store loads
the views, drops what was already resolved and keeps the decisions.

Plaid's sign, as in the engine: amount above 0 is money out, below 0 is in.
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from decimal import Decimal

from autoledge.services.reconciliation import (
    DUE_GRACE_DAYS,
    NO_DUE_WINDOW_DAYS,
    InvoiceView,
    TransactionView,
    payment_window,
)

SHORT_PAID = "short_paid"
OVERPAID = "overpaid"
OVERDUE_UNPAID = "overdue_unpaid"

HIGH = "high"
MEDIUM = "medium"
LOW = "low"
SEVERITY_ORDER = {HIGH: 0, MEDIUM: 1, LOW: 2}

FEE_SHARE = Decimal("0.02")  # a gap this small is usually a fee or a discount
SMALL_SHARE = Decimal("0.10")
OVERDUE_MEDIUM_DAYS = 30
OVERDUE_HIGH_DAYS = 60


@dataclass(frozen=True)
class Discrepancy:
    kind: str
    severity: str  # high | medium | low
    invoice_ids: tuple[uuid.UUID, ...]
    transaction_ids: tuple[uuid.UUID, ...]
    amount: Decimal  # the gap the flag is about (always > 0)
    currency: str | None
    detail: str  # plain English; the amounts travel in the fields
    days: int | None = None  # days overdue, for overdue_unpaid

    @property
    def key(self) -> str:
        """Stable across reads: the kind and the records involved. A
        resolution is stored under it, so a resolved flag never comes back
        for the same records."""
        ids = sorted(str(i) for i in (*self.invoice_ids, *self.transaction_ids))
        return ":".join([self.kind, *ids])


def _share_severity(gap: Decimal, whole: Decimal) -> str:
    share = gap / whole
    if share <= FEE_SHARE:
        return LOW
    if share <= SMALL_SHARE:
        return MEDIUM
    return HIGH


def _days_past_due(invoice: InvoiceView, today: dt.date) -> int:
    reference = invoice.due_date or invoice.issue_date + dt.timedelta(
        days=NO_DUE_WINDOW_DAYS
    )
    return (today - reference).days


def short_paid(invoices: list[InvoiceView], today: dt.date) -> list[Discrepancy]:
    """Partly paid invoices whose payment window has ended: what was received
    fell short of the total, and nothing more is expected."""
    found = []
    for invoice in invoices:
        if invoice.matched <= 0 or invoice.remaining <= 0:
            continue
        if today <= payment_window(invoice)[1]:
            continue
        found.append(
            Discrepancy(
                kind=SHORT_PAID,
                severity=_share_severity(invoice.remaining, invoice.total),
                invoice_ids=(invoice.id,),
                transaction_ids=(),
                amount=invoice.remaining,
                currency=invoice.currency,
                detail="The payments received are less than the invoice total "
                "and its payment window has ended",
            )
        )
    return found


def overpaid(transactions: list[TransactionView]) -> list[Discrepancy]:
    """Posted transactions matched to invoices with part of them left over:
    more was paid than the invoices they were matched to."""
    found = []
    for txn in transactions:
        if txn.removed or txn.pending or txn.allocated <= 0:
            continue
        if txn.remaining <= 0:
            continue
        found.append(
            Discrepancy(
                kind=OVERPAID,
                severity=LOW
                if _share_severity(txn.remaining, abs(txn.amount)) == LOW
                else MEDIUM,
                invoice_ids=(),
                transaction_ids=(txn.id,),
                amount=txn.remaining,
                currency=txn.currency,
                detail="Part of this payment isn't matched to any invoice",
            )
        )
    return found


def overdue_unpaid(invoices: list[InvoiceView], today: dt.date) -> list[Discrepancy]:
    """Invoices with nothing matched, past their due date (or the usual
    window when they have none) by more than the grace period."""
    found = []
    for invoice in invoices:
        if invoice.matched > 0:
            continue
        days = _days_past_due(invoice, today)
        if days <= DUE_GRACE_DAYS:
            continue
        if days > OVERDUE_HIGH_DAYS:
            severity = HIGH
        elif days > OVERDUE_MEDIUM_DAYS:
            severity = MEDIUM
        else:
            severity = LOW
        found.append(
            Discrepancy(
                kind=OVERDUE_UNPAID,
                severity=severity,
                invoice_ids=(invoice.id,),
                transaction_ids=(),
                amount=invoice.total,
                currency=invoice.currency,
                detail="No payment has been matched and the invoice is past due",
                days=days,
            )
        )
    return found


def sort_key(discrepancy: Discrepancy) -> tuple[int, str, str]:
    """Most severe first, then by kind and records, so the order never depends
    on the input order."""
    return (
        SEVERITY_ORDER[discrepancy.severity],
        discrepancy.kind,
        discrepancy.key,
    )


def detect(
    invoices: list[InvoiceView],
    transactions: list[TransactionView],
    today: dt.date,
) -> list[Discrepancy]:
    """Every discrepancy the detectors find, most severe first."""
    found = [
        *short_paid(invoices, today),
        *overpaid(transactions),
        *overdue_unpaid(invoices, today),
    ]
    return sorted(found, key=sort_key)
