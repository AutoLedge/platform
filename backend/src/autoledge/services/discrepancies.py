"""Discrepancy detection, pure half: no database, no clock, no logging.

Each detector takes the reconciliation engine's plain views (and `today`
where time matters) and returns the discrepancies it finds, with the numbers
behind each one so a member can judge it before resolving it. The store loads
the views, drops what was already resolved and keeps the decisions.

Plaid's sign, as in the engine: amount above 0 is money out, below 0 is in.
"""

import datetime as dt
import statistics
import uuid
from dataclasses import dataclass
from decimal import Decimal

from autoledge.services.names import name_words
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
DUPLICATE_INVOICE = "duplicate_invoice"
DUPLICATE_PAYMENT = "duplicate_payment"
UNUSUAL_TRANSACTION = "unusual_transaction"

HIGH = "high"
MEDIUM = "medium"
LOW = "low"
SEVERITY_ORDER = {HIGH: 0, MEDIUM: 1, LOW: 2}

FEE_SHARE = Decimal("0.02")  # a gap this small is usually a fee or a discount
SMALL_SHARE = Decimal("0.10")
OVERDUE_MEDIUM_DAYS = 30
OVERDUE_HIGH_DAYS = 60
DUPLICATE_INVOICE_DAYS = 7  # issue dates this close, same counterparty and total
DUPLICATE_PAYMENT_DAYS = 3  # posting dates this close, same payee and amount
MIN_HISTORY = 5  # past transactions needed before judging an amount
UNUSUAL_Z = Decimal("3.5")  # modified z-score cut-off (Iglewicz and Hoaglin)
UNUSUAL_HIGH_Z = Decimal("7")
MAD_SCALE = Decimal("0.6745")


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
        if invoice.matched > 0 or invoice.remaining <= 0:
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


def _close_pairs(items, group_key, date_of, max_days):
    """Pairs of items with the same group key whose dates are at most
    `max_days` apart, each pair in date order."""
    groups = {}
    for item in items:
        key = group_key(item)
        if key is not None:
            groups.setdefault(key, []).append(item)
    pairs = []
    for members in groups.values():
        members.sort(key=lambda item: (date_of(item), str(item.id)))
        for i, first in enumerate(members):
            for second in members[i + 1 :]:
                if (date_of(second) - date_of(first)).days > max_days:
                    break
                pairs.append((first, second))
    return pairs


def duplicate_invoices(invoices: list[InvoiceView]) -> list[Discrepancy]:
    """Invoices for the same counterparty, direction and total issued within
    a few days of each other: probably entered twice under two numbers."""
    pairs = _close_pairs(
        invoices,
        lambda i: (
            i.counterparty_normalized,
            i.direction,
            i.currency,
            i.total,
        ),
        lambda i: i.issue_date,
        DUPLICATE_INVOICE_DAYS,
    )
    return [
        Discrepancy(
            kind=DUPLICATE_INVOICE,
            severity=HIGH if first.matched > 0 and second.matched > 0 else MEDIUM,
            invoice_ids=(first.id, second.id),
            transaction_ids=(),
            amount=first.total,
            currency=first.currency,
            detail="Two invoices for the same counterparty and total were "
            "issued a few days apart",
        )
        for first, second in pairs
    ]


def _payee(txn: TransactionView) -> str | None:
    words = name_words(txn.merchant_name or txn.description or "")
    return " ".join(words) or None


def duplicate_payments(transactions: list[TransactionView]) -> list[Discrepancy]:
    """Posted transactions with the same payee, amount and direction a few
    days apart: possibly charged or paid twice."""
    live = [t for t in transactions if not (t.removed or t.pending or t.marked)]
    pairs = _close_pairs(
        live,
        lambda t: (_payee(t), t.currency, t.amount) if _payee(t) else None,
        lambda t: t.date,
        DUPLICATE_PAYMENT_DAYS,
    )
    return [
        Discrepancy(
            kind=DUPLICATE_PAYMENT,
            severity=MEDIUM,
            invoice_ids=(),
            transaction_ids=(first.id, second.id),
            amount=abs(first.amount),
            currency=first.currency,
            detail="Two transactions with the same payee and amount were "
            "posted a few days apart",
        )
        for first, second in pairs
    ]


def _modified_z(amount: Decimal, history: list[Decimal]) -> Decimal | None:
    """How far `amount` sits from the history's median, in robust standard
    deviations (median absolute deviation). None when the history is all one
    amount and `amount` equals it; when it differs from such a history, it
    counts as unusual only if it is more than double or under half."""
    median = statistics.median(history)
    mad = statistics.median(abs(h - median) for h in history)
    if mad == 0:
        if amount > median * 2 or amount * 2 < median:
            return Decimal("Infinity")
        return None
    return MAD_SCALE * abs(amount - median) / mad


def unusual_transactions(transactions: list[TransactionView]) -> list[Discrepancy]:
    """Posted transactions whose amount is far from the usual for their payee,
    or for their category when the payee has too little history. Compared with
    the same direction and currency only."""
    live = [t for t in transactions if not (t.removed or t.pending)]
    by_payee: dict[tuple, list[TransactionView]] = {}
    by_category: dict[tuple, list[TransactionView]] = {}
    for t in live:
        side = (t.amount > 0, t.currency)
        if payee := _payee(t):
            by_payee.setdefault((payee, *side), []).append(t)
        if t.category:
            by_category.setdefault((t.category, *side), []).append(t)

    found = []
    for t in live:
        side = (t.amount > 0, t.currency)
        basis, peers = "payee", by_payee.get((_payee(t), *side), [])
        if len(peers) - 1 < MIN_HISTORY:
            basis, peers = "category", by_category.get((t.category, *side), [])
        history = [abs(p.amount) for p in peers if p.id != t.id]
        if len(history) < MIN_HISTORY:
            continue
        z = _modified_z(abs(t.amount), history)
        if z is None or z <= UNUSUAL_Z:
            continue
        median = statistics.median(history)
        found.append(
            Discrepancy(
                kind=UNUSUAL_TRANSACTION,
                severity=HIGH if z > UNUSUAL_HIGH_Z else MEDIUM,
                invoice_ids=(),
                transaction_ids=(t.id,),
                amount=abs(abs(t.amount) - median),
                currency=t.currency,
                detail=f"The amount is far from this {basis}'s usual amount",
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
        *duplicate_invoices(invoices),
        *duplicate_payments(transactions),
        *unusual_transactions(transactions),
    ]
    return sorted(found, key=sort_key)
