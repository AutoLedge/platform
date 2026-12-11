"""The reconciliation engine, pure half: no database, no clock, no logging.

It takes plain views of invoices and transactions and answers: may this pair
be matched, how well does it fit, which pairs to suggest, how much may be
allocated, and why a confirmed match needs attention. The routes load the
views and store the decisions.

Plaid's sign: a transaction amount above 0 is money OUT (pays a payable
invoice), below 0 is money IN (pays a receivable one). 0 fits neither.
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from decimal import Decimal

from autoledge.services.names import name_words

# --- Scoring constants (tests pin every value) --------------------------------

W_AMOUNT = 60  # remaining amounts equal exactly
W_DATE_IN = 25  # transaction date inside the payment window
W_DATE_NEAR = 10  # just before or after the window
W_NAME_ALL = 15  # every word of the counterparty name in the bank text
W_NAME_SOME = 7  # some of them
SUGGEST_THRESHOLD = 70  # an exact amount alone (60) is not enough
DUE_GRACE_DAYS = 14  # the window ends this long after the due date
NO_DUE_WINDOW_DAYS = 45  # ... or this long after the issue date
NEAR_BEFORE_DAYS = 7  # "near" before the window starts
NEAR_AFTER_DAYS = 14  # "near" after the window ends
MAX_CANDIDATES = 50  # longest manual-match candidate list

PAYABLE = "payable"
RECEIVABLE = "receivable"
ZERO = Decimal("0")


# --- Views and results --------------------------------------------------------


@dataclass(frozen=True)
class InvoiceView:
    id: uuid.UUID
    direction: str  # "payable" | "receivable"
    currency: str
    total: Decimal
    matched: Decimal  # amount_matched: the sum of its confirmed matches
    issue_date: dt.date
    due_date: dt.date | None
    counterparty_normalized: str
    written_off: Decimal = ZERO  # settled without a bank payment

    @property
    def remaining(self) -> Decimal:
        return self.total - self.matched - self.written_off


@dataclass(frozen=True)
class TransactionView:
    id: uuid.UUID
    amount: Decimal  # Plaid sign
    currency: str | None
    date: dt.date
    pending: bool
    removed: bool
    marked: bool  # "No invoice needed"
    merchant_name: str | None
    description: str | None
    allocated: Decimal  # the sum of its confirmed matches
    category: str | None = None  # Plaid's detailed category

    @property
    def remaining(self) -> Decimal:
        """Unallocated: abs(amount) minus the confirmed allocations. Below 0
        only if the bank lowered the amount after matching."""
        return abs(self.amount) - self.allocated


@dataclass(frozen=True)
class Reason:
    code: str
    points: int
    detail: str  # plain English for a bookkeeper; never an amount


@dataclass(frozen=True)
class Score:
    points: int  # 0..100
    reasons: list[Reason]


@dataclass(frozen=True)
class Suggestion:
    invoice_id: uuid.UUID
    transaction_id: uuid.UUID
    score: Score
    closeness: int  # days between the transaction and the due (or issue) date
    amount: Decimal  # what confirming would allocate


# --- Eligibility --------------------------------------------------------------


def sign_fits(direction: str, amount: Decimal) -> bool:
    """Payable is paid by money out (> 0), receivable by money in (< 0)."""
    if direction == PAYABLE:
        return amount > 0
    if direction == RECEIVABLE:
        return amount < 0
    return False


def eligibility_problem(invoice: InvoiceView, txn: TransactionView) -> str | None:
    """The first reason the pair can't be matched, or None. In this order:
    removed, pending, marked_no_invoice, no_currency, currency_mismatch,
    direction_mismatch."""
    if txn.removed:
        return "removed"
    if txn.pending:
        return "pending"
    if txn.marked:
        return "marked_no_invoice"
    if txn.currency is None:
        return "no_currency"
    if txn.currency != invoice.currency:
        return "currency_mismatch"
    if not sign_fits(invoice.direction, txn.amount):
        return "direction_mismatch"
    return None


# --- Scoring ------------------------------------------------------------------


def payment_window(invoice: InvoiceView) -> tuple[dt.date, dt.date]:
    """The dates a payment is expected in, both inclusive."""
    if invoice.due_date is not None:
        end = invoice.due_date + dt.timedelta(days=DUE_GRACE_DAYS)
    else:
        end = invoice.issue_date + dt.timedelta(days=NO_DUE_WINDOW_DAYS)
    return invoice.issue_date, end


def _amount_reason(invoice: InvoiceView, txn: TransactionView) -> Reason | None:
    remaining = invoice.remaining
    if remaining > 0 and txn.remaining == remaining:
        return Reason(
            "amount_exact",
            W_AMOUNT,
            "The transaction's unallocated amount equals what is left on the invoice",
        )
    return None


def _date_reason(invoice: InvoiceView, txn: TransactionView) -> Reason | None:
    start, end = payment_window(invoice)
    if start <= txn.date <= end:
        return Reason(
            "date_in_window",
            W_DATE_IN,
            "The transaction date falls between the invoice date and shortly "
            "after its due date",
        )
    near_start = start - dt.timedelta(days=NEAR_BEFORE_DAYS)
    near_end = end + dt.timedelta(days=NEAR_AFTER_DAYS)
    if near_start <= txn.date <= near_end:
        return Reason(
            "date_near_window",
            W_DATE_NEAR,
            "The transaction date is close to the invoice's payment window",
        )
    return None


def _name_reason(invoice: InvoiceView, txn: TransactionView) -> Reason | None:
    wanted = set(invoice.counterparty_normalized.split())
    if not wanted:
        return None
    found = set(name_words(txn.merchant_name or "")) | set(
        name_words(txn.description or "")
    )
    common = wanted & found
    if common == wanted:
        return Reason(
            "name_all_words",
            W_NAME_ALL,
            "The bank text contains the counterparty's name",
        )
    if common:
        return Reason(
            "name_some_words",
            W_NAME_SOME,
            "The bank text contains part of the counterparty's name",
        )
    return None


def score_pair(invoice: InvoiceView, txn: TransactionView) -> Score:
    """0..100 from the amount, the date and the name. Doesn't check
    eligibility: call eligibility_problem for that."""
    reasons = [
        reason
        for reason in (
            _amount_reason(invoice, txn),
            _date_reason(invoice, txn),
            _name_reason(invoice, txn),
        )
        if reason is not None
    ]
    return Score(points=sum(r.points for r in reasons), reasons=reasons)


def closeness_days(invoice: InvoiceView, txn: TransactionView) -> int:
    """Days between the transaction and the invoice's due date (issue date if
    it has none): the tie-break between equal scores."""
    target = invoice.due_date or invoice.issue_date
    return abs((txn.date - target).days)


# --- Allocation ---------------------------------------------------------------


def max_allocation(invoice: InvoiceView, txn: TransactionView) -> Decimal:
    """The most that can be allocated: the smaller remainder, never below 0."""
    return max(min(invoice.remaining, txn.remaining), ZERO)


def allocation_problem(
    invoice: InvoiceView, txn: TransactionView, amount: Decimal
) -> str | None:
    """non_positive, exceeds_invoice_remaining, exceeds_transaction_remaining,
    or None when `amount` may be allocated."""
    if amount <= 0:
        return "non_positive"
    if amount > invoice.remaining:
        return "exceeds_invoice_remaining"
    if amount > txn.remaining:
        return "exceeds_transaction_remaining"
    return None


# --- Suggestions --------------------------------------------------------------


def select_suggestions(
    invoices: list[InvoiceView],
    transactions: list[TransactionView],
    excluded_pairs: set[tuple[uuid.UUID, uuid.UUID]],
) -> list[Suggestion]:
    """The suggested pairs, best first: eligible, undecided, with both
    remainders above 0 and a score of at least SUGGEST_THRESHOLD. Greedy:
    walking the ranked pairs, a pair is taken only if neither its invoice nor
    its transaction was taken already, so each appears at most once.

    Ranked by (-points, closeness, invoice id, transaction id), so equal
    scores (recurring same-amount bills) pair by date and the result never
    depends on input order. Cost is invoices x transactions, fine for one
    small business's open items.
    """
    ranked: list[tuple[tuple, Suggestion]] = []
    for invoice in invoices:
        if invoice.remaining <= 0:
            continue
        for txn in transactions:
            if txn.remaining <= 0 or (invoice.id, txn.id) in excluded_pairs:
                continue
            if eligibility_problem(invoice, txn) is not None:
                continue
            score = score_pair(invoice, txn)
            if score.points < SUGGEST_THRESHOLD:
                continue
            closeness = closeness_days(invoice, txn)
            suggestion = Suggestion(
                invoice_id=invoice.id,
                transaction_id=txn.id,
                score=score,
                closeness=closeness,
                amount=max_allocation(invoice, txn),
            )
            key = (-score.points, closeness, str(invoice.id), str(txn.id))
            ranked.append((key, suggestion))
    ranked.sort(key=lambda pair: pair[0])

    taken_invoices: set[uuid.UUID] = set()
    taken_transactions: set[uuid.UUID] = set()
    result = []
    for _, suggestion in ranked:
        if (
            suggestion.invoice_id in taken_invoices
            or suggestion.transaction_id in taken_transactions
        ):
            continue
        taken_invoices.add(suggestion.invoice_id)
        taken_transactions.add(suggestion.transaction_id)
        result.append(suggestion)
    return result


def suggestion_sort_key(suggestion: Suggestion) -> tuple[int, int, str, str]:
    """The order select_suggestions returns, for paging by cursor."""
    return (
        -suggestion.score.points,
        suggestion.closeness,
        str(suggestion.invoice_id),
        str(suggestion.transaction_id),
    )


# --- Needs attention ----------------------------------------------------------


def needs_attention_reasons(
    match_amount: Decimal, invoice: InvoiceView, txn: TransactionView
) -> list[str]:
    """Why one CONFIRMED match is no longer true, in a fixed order; empty when
    it is fine. `txn.allocated` is the sum of all the transaction's confirmed
    matches, so a lowered amount flags every match on it. `match_amount` is
    this match's own allocation (always within txn.allocated)."""
    reasons = []
    if txn.removed:
        reasons.append("transaction_removed")
    elif abs(txn.amount) < txn.allocated:
        reasons.append("amount_changed")
    if txn.currency is None or txn.currency != invoice.currency:
        reasons.append("currency_changed")
    if not sign_fits(invoice.direction, txn.amount):
        reasons.append("direction_changed")
    if txn.pending:
        reasons.append("now_pending")
    return reasons
