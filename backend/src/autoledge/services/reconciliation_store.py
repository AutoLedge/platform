"""The reconciliation engine, database half: locks, decisions, the
"No invoice needed" mark, and the reads behind suggestions and candidates.
The rules themselves live in the pure half (services/reconciliation.py);
this module loads its views and stores the results.

Locking: the invoice row, THEN the transaction row, `SELECT ... FOR UPDATE`,
in every path that takes both (a different order could deadlock). Sums are
read after the locks, so they include whatever a racing request committed
first. invoices.amount_matched is recomputed from the confirmed matches,
never incremented, and never trusted for the allocation check.

Reads take no locks and run a fixed number of queries, whatever the amount
of data. They use the stored amount_matched (kept equal to the confirmed sum
by every decision); only the allocation check recomputes it.

Functions flush but never commit: the caller commits, which releases the
locks. Errors are ReconciliationError subclasses, which the routes turn into
404, 422 or 409.
"""

import dataclasses
import datetime as dt
import uuid
from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import ColumnElement, Subquery, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from autoledge.models import (
    Counterparty,
    Invoice,
    MatchSource,
    MatchStatus,
    ReconciliationMatch,
    Transaction,
)
from autoledge.services import reconciliation as engine
from autoledge.services.reconciliation_queries import (
    allocated,
    confirmed_allocations,
    unallocated,
)

CENT = Decimal("0.01")


class ReconciliationError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(ReconciliationError):
    """Unknown, or another business's (never say which)."""


class InvalidError(ReconciliationError):
    """The request can't be right whatever the current state (422)."""


class ConflictError(ReconciliationError):
    """The current state refuses it (409): it may succeed after another
    change, such as an unmatch."""


ELIGIBILITY_MESSAGES = {
    "removed": "The bank removed this transaction",
    "pending": "This transaction is still pending",
    "no_currency": "This transaction has no currency, so it can't be matched",
    "currency_mismatch": "The transaction and the invoice are in different currencies",
    "direction_mismatch": "A payable invoice is paid by money out and a "
    "receivable invoice by money in: this transaction goes the other way",
}
MARKED_MESSAGE = "This transaction is marked 'No invoice needed'"


def _money(value: Decimal) -> str:
    """An amount for a message: two decimals unless that would round it."""
    rounded = value.quantize(CENT)
    return f"{rounded if rounded == value else value:f}"


# --- locks and views ----------------------------------------------------------


def lock_invoice(db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID) -> Invoice:
    invoice = db.scalars(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.business_id == business_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if invoice is None:
        raise NotFoundError("Invoice not found")
    return invoice


def lock_transaction(
    db: Session, business_id: uuid.UUID, transaction_id: uuid.UUID
) -> Transaction:
    """Removed transactions too: unmatching one is the main Needs attention
    action. Callers that refuse them say so."""
    txn = db.scalars(
        select(Transaction)
        .where(Transaction.id == transaction_id, Transaction.business_id == business_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if txn is None:
        raise NotFoundError("Transaction not found")
    return txn


def _confirmed_sum(db: Session, column, value: uuid.UUID) -> Decimal:
    return db.scalar(
        select(func.coalesce(func.sum(ReconciliationMatch.amount), 0)).where(
            column == value, ReconciliationMatch.status == MatchStatus.CONFIRMED
        )
    )


def _invoice_view(
    invoice: Invoice, counterparty_normalized: str, matched: Decimal
) -> engine.InvoiceView:
    return engine.InvoiceView(
        id=invoice.id,
        direction=invoice.direction.value,
        currency=invoice.currency,
        total=invoice.total,
        matched=matched,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        counterparty_normalized=counterparty_normalized,
        written_off=invoice.amount_written_off,
    )


def _transaction_view(txn: Transaction, allocated: Decimal) -> engine.TransactionView:
    return engine.TransactionView(
        id=txn.id,
        amount=txn.amount,
        currency=txn.currency,
        date=txn.date,
        pending=txn.pending,
        removed=txn.removed_at is not None,
        marked=txn.no_invoice_marked_at is not None,
        merchant_name=txn.merchant_name,
        description=txn.description,
        allocated=allocated,
        category=txn.category,
    )


def invoice_view(db: Session, invoice: Invoice) -> engine.InvoiceView:
    """`matched` is the sum of the confirmed matches, not the stored column."""
    normalized = db.scalar(
        select(Counterparty.normalized_name).where(
            Counterparty.id == invoice.counterparty_id
        )
    )
    matched = _confirmed_sum(db, ReconciliationMatch.invoice_id, invoice.id)
    return _invoice_view(invoice, normalized, matched)


def transaction_view(db: Session, txn: Transaction) -> engine.TransactionView:
    allocated = _confirmed_sum(db, ReconciliationMatch.transaction_id, txn.id)
    return _transaction_view(txn, allocated)


def recompute_amount_matched(db: Session, invoice: Invoice) -> None:
    """Set amount_matched to the sum of the invoice's confirmed matches."""
    db.flush()
    invoice.amount_matched = _confirmed_sum(
        db, ReconciliationMatch.invoice_id, invoice.id
    )
    db.flush()  # eager_defaults reloads the generated reconciliation_status


# --- decisions ----------------------------------------------------------------


def decide(
    db: Session,
    business_id: uuid.UUID,
    user_id: uuid.UUID | None,
    invoice_id: uuid.UUID,
    transaction_id: uuid.UUID,
    decision: MatchStatus,
    amount: Decimal | None = None,
    source: MatchSource = MatchSource.MANUAL,
) -> ReconciliationMatch:
    """Store a member's decision about the pair. A confirmation allocates
    `amount` (default: as much as both sides have left)."""
    invoice = lock_invoice(db, business_id, invoice_id)
    txn = lock_transaction(db, business_id, transaction_id)
    invoice_v = invoice_view(db, invoice)
    txn_v = transaction_view(db, txn)

    problem = engine.eligibility_problem(invoice_v, txn_v)
    if problem == "marked_no_invoice":
        raise ConflictError(MARKED_MESSAGE)
    if problem is not None:
        raise InvalidError(ELIGIBILITY_MESSAGES[problem])

    decided = db.scalar(
        select(
            exists().where(
                ReconciliationMatch.invoice_id == invoice.id,
                ReconciliationMatch.transaction_id == txn.id,
            )
        )
    )
    if decided:
        raise ConflictError("This pair already has a decision")

    if decision == MatchStatus.REJECTED:
        if amount is not None:
            raise InvalidError("A rejection has no amount")
    else:
        amount = _allocation(invoice_v, txn_v, amount)

    score = engine.score_pair(invoice_v, txn_v)  # before this allocation counts
    match = ReconciliationMatch(
        business_id=business_id,
        invoice_id=invoice.id,
        transaction_id=txn.id,
        amount=amount,
        status=decision,
        source=source,
        score=score.points,
        reasons=[dataclasses.asdict(reason) for reason in score.reasons],
        decided_by=user_id,
    )
    db.add(match)
    if decision == MatchStatus.CONFIRMED:
        recompute_amount_matched(db, invoice)
    db.flush()
    return match


def _allocation(
    invoice: engine.InvoiceView, txn: engine.TransactionView, amount: Decimal | None
) -> Decimal:
    """The amount to confirm, or the reason it can't be."""
    if amount is None:
        amount = engine.max_allocation(invoice, txn)
        if amount == 0:  # one side is used up: say which
            if invoice.remaining <= 0:
                raise ConflictError("Nothing is left to match on the invoice")
            raise ConflictError("Nothing is left to match on the transaction")
    problem = engine.allocation_problem(invoice, txn, amount)
    if problem == "non_positive":
        raise InvalidError("The amount must be above 0")
    if problem == "exceeds_invoice_remaining":
        raise ConflictError(
            "The amount is more than what is left on the invoice "
            f"({_money(max(invoice.remaining, engine.ZERO))} {invoice.currency})"
        )
    if problem == "exceeds_transaction_remaining":
        raise ConflictError(
            "The amount is more than what is left of the transaction "
            f"({_money(max(txn.remaining, engine.ZERO))} {txn.currency})"
        )
    return amount


def unmatch(db: Session, business_id: uuid.UUID, match_id: uuid.UUID) -> None:
    """Delete a decision (confirmed or rejected), whatever state its
    transaction is in now."""
    ids = db.execute(
        select(
            ReconciliationMatch.invoice_id, ReconciliationMatch.transaction_id
        ).where(
            ReconciliationMatch.id == match_id,
            ReconciliationMatch.business_id == business_id,
        )
    ).one_or_none()
    if ids is None:
        raise NotFoundError("Match not found")
    invoice = lock_invoice(db, business_id, ids.invoice_id)
    lock_transaction(db, business_id, ids.transaction_id)
    # A racing unmatch may have deleted it while this one waited.
    match = db.scalars(
        select(ReconciliationMatch)
        .where(ReconciliationMatch.id == match_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if match is None:
        raise NotFoundError("Match not found")
    was_confirmed = match.status == MatchStatus.CONFIRMED
    db.delete(match)
    if was_confirmed:
        recompute_amount_matched(db, invoice)
    db.flush()


# --- No invoice needed --------------------------------------------------------


def mark_no_invoice(
    db: Session, business_id: uuid.UUID, user_id: uuid.UUID | None, txn_id: uuid.UUID
) -> Transaction:
    """Idempotent: an already marked transaction is returned unchanged."""
    txn = lock_transaction(db, business_id, txn_id)
    if txn.removed_at is not None:
        raise NotFoundError("Transaction not found")
    if txn.no_invoice_marked_at is not None:
        return txn
    if txn.pending:
        raise InvalidError("A pending transaction can't be marked")
    if _confirmed_sum(db, ReconciliationMatch.transaction_id, txn.id) > 0:
        raise ConflictError("Unmatch this transaction before marking it")
    txn.no_invoice_marked_at = dt.datetime.now(dt.UTC)
    txn.no_invoice_marked_by = user_id
    db.flush()
    return txn


def unmark_no_invoice(
    db: Session, business_id: uuid.UUID, txn_id: uuid.UUID
) -> Transaction:
    """Idempotent: an unmarked transaction is returned unchanged."""
    txn = lock_transaction(db, business_id, txn_id)
    if txn.removed_at is not None:
        raise NotFoundError("Transaction not found")
    txn.no_invoice_marked_at = None
    txn.no_invoice_marked_by = None
    db.flush()
    return txn


# --- reads: suggestions and candidates ----------------------------------------


@dataclasses.dataclass(frozen=True)
class InvoiceRow:
    invoice: Invoice
    counterparty_name: str
    view: engine.InvoiceView


@dataclasses.dataclass(frozen=True)
class TransactionRow:
    txn: Transaction
    view: engine.TransactionView


def _invoice_rows(db: Session, *where: ColumnElement[bool]) -> list[InvoiceRow]:
    rows = db.execute(
        select(Invoice, Counterparty.name, Counterparty.normalized_name)
        .join(Counterparty, Counterparty.id == Invoice.counterparty_id)
        .where(*where)
    ).all()
    return [
        InvoiceRow(
            invoice, name, _invoice_view(invoice, normalized, invoice.amount_matched)
        )
        for invoice, name, normalized in rows
    ]


def _transaction_rows(
    db: Session,
    business_id: uuid.UUID,
    where: Callable[[Subquery], ColumnElement[bool]],
) -> list[TransactionRow]:
    """`where(allocations)` filters; it gets the joined allocation subquery."""
    allocations = confirmed_allocations(business_id)
    rows = db.execute(
        select(Transaction, allocated(allocations))
        .outerjoin(allocations, allocations.c.transaction_id == Transaction.id)
        .where(Transaction.business_id == business_id, where(allocations))
    ).all()
    return [TransactionRow(txn, _transaction_view(txn, amount)) for txn, amount in rows]


def _open_invoice() -> ColumnElement[bool]:
    return Invoice.total - Invoice.amount_matched - Invoice.amount_written_off > 0


def _open_transaction(allocations: Subquery) -> ColumnElement[bool]:
    """Live, posted, unmarked, with a currency and something left to
    allocate: the transactions that can still be matched."""
    return and_(
        Transaction.removed_at.is_(None),
        Transaction.pending.is_(False),
        Transaction.no_invoice_marked_at.is_(None),
        Transaction.currency.is_not(None),
        unallocated(allocations) > 0,
    )


@dataclasses.dataclass(frozen=True)
class Suggestions:
    items: list[engine.Suggestion]  # best first, as select_suggestions ranks
    invoices: dict[uuid.UUID, InvoiceRow]
    transactions: dict[uuid.UUID, TransactionRow]


def suggestions(db: Session, business_id: uuid.UUID) -> Suggestions:
    """The business's whole suggestion list, computed now. Three queries."""
    invoices = _invoice_rows(db, Invoice.business_id == business_id, _open_invoice())
    transactions = _transaction_rows(db, business_id, _open_transaction)
    decided = set(
        db.execute(
            select(
                ReconciliationMatch.invoice_id, ReconciliationMatch.transaction_id
            ).where(ReconciliationMatch.business_id == business_id)
        ).tuples()
    )
    items = engine.select_suggestions(
        [row.view for row in invoices], [row.view for row in transactions], decided
    )
    return Suggestions(
        items=items,
        invoices={row.invoice.id: row for row in invoices},
        transactions={row.txn.id: row for row in transactions},
    )


@dataclasses.dataclass(frozen=True)
class Candidate:
    """The other side of a possible pair, as offered for a manual match."""

    row: InvoiceRow | TransactionRow
    score: engine.Score
    closeness: int
    suggested_amount: Decimal  # max_allocation; 0 for a decided pair
    existing_match: ReconciliationMatch | None


def _rank(
    pairs: list[
        tuple[
            engine.InvoiceView,
            engine.TransactionView,
            InvoiceRow | TransactionRow,
            ReconciliationMatch | None,
        ]
    ],
) -> list[Candidate]:
    """(invoice, transaction, the other side's row, the pair's decision):
    eligible or decided pairs, best first, at most MAX_CANDIDATES."""
    ranked = []
    for invoice, txn, row, match in pairs:
        if match is None and engine.eligibility_problem(invoice, txn) is not None:
            continue
        ranked.append(
            Candidate(
                row=row,
                score=engine.score_pair(invoice, txn),
                closeness=engine.closeness_days(invoice, txn),
                suggested_amount=(
                    engine.ZERO if match else engine.max_allocation(invoice, txn)
                ),
                existing_match=match,
            )
        )
    ranked.sort(key=lambda c: (-c.score.points, c.closeness, str(c.row.view.id)))
    return ranked[: engine.MAX_CANDIDATES]


def _matches(db: Session, *where: ColumnElement[bool]) -> list[ReconciliationMatch]:
    return list(db.scalars(select(ReconciliationMatch).where(*where)))


def invoice_candidates(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> list[Candidate]:
    """Transactions that could pay the invoice, and those already decided
    about it. Three queries."""
    found = _invoice_rows(
        db, Invoice.id == invoice_id, Invoice.business_id == business_id
    )
    if not found:
        raise NotFoundError("Invoice not found")
    invoice = found[0]
    matches = {
        m.transaction_id: m
        for m in _matches(db, ReconciliationMatch.invoice_id == invoice_id)
    }
    others = _transaction_rows(
        db,
        business_id,
        lambda allocations: or_(
            _open_transaction(allocations), Transaction.id.in_(list(matches))
        ),
    )
    return _rank(
        [(invoice.view, row.view, row, matches.get(row.txn.id)) for row in others]
    )


def transaction_candidates(
    db: Session, business_id: uuid.UUID, txn_id: uuid.UUID
) -> list[Candidate]:
    """Invoices the transaction could pay, and those already decided about
    it. Three queries. A removed transaction is not found."""
    found = _transaction_rows(
        db,
        business_id,
        lambda _: and_(Transaction.id == txn_id, Transaction.removed_at.is_(None)),
    )
    if not found:
        raise NotFoundError("Transaction not found")
    txn = found[0]
    matches = {
        m.invoice_id: m
        for m in _matches(db, ReconciliationMatch.transaction_id == txn_id)
    }
    others = _invoice_rows(
        db,
        Invoice.business_id == business_id,
        or_(_open_invoice(), Invoice.id.in_(list(matches))),
    )
    return _rank(
        [(row.view, txn.view, row, matches.get(row.invoice.id)) for row in others]
    )


# --- reads: needs attention ---------------------------------------------------


@dataclasses.dataclass(frozen=True)
class AttentionRow:
    """A confirmed match that is no longer true, and why."""

    match: ReconciliationMatch
    invoice: Invoice
    counterparty_name: str
    txn: Transaction
    reasons: list[str]  # needs_attention_reasons' codes, never empty


def needs_attention_matches(db: Session, business_id: uuid.UUID) -> list[AttentionRow]:
    """The business's confirmed matches whose transaction the bank removed or
    changed, newest decision first. One query loads every confirmed match with
    its invoice, transaction and the transaction's confirmed allocation; the
    rules run in Python (needs_attention_reasons), so the list, the summary
    count and the sync notice share one source of truth. A business has at
    most a few hundred confirmed matches."""
    allocations = confirmed_allocations(business_id)
    rows = db.execute(
        select(
            ReconciliationMatch,
            Invoice,
            Counterparty.name,
            Counterparty.normalized_name,
            Transaction,
            allocated(allocations),
        )
        .join(Invoice, Invoice.id == ReconciliationMatch.invoice_id)
        .join(Counterparty, Counterparty.id == Invoice.counterparty_id)
        .join(Transaction, Transaction.id == ReconciliationMatch.transaction_id)
        .outerjoin(allocations, allocations.c.transaction_id == Transaction.id)
        .where(
            ReconciliationMatch.business_id == business_id,
            ReconciliationMatch.status == MatchStatus.CONFIRMED,
        )
        .order_by(ReconciliationMatch.decided_at.desc(), ReconciliationMatch.id)
    ).all()
    flagged = []
    for match, invoice, name, normalized, txn, amount_allocated in rows:
        reasons = engine.needs_attention_reasons(
            match.amount,
            _invoice_view(invoice, normalized, invoice.amount_matched),
            _transaction_view(txn, amount_allocated),
        )
        if reasons:
            flagged.append(AttentionRow(match, invoice, name, txn, reasons))
    return flagged


def needs_attention_ids(db: Session, business_id: uuid.UUID) -> set[uuid.UUID]:
    """The ids of the matches needs_attention_matches lists."""
    return {row.match.id for row in needs_attention_matches(db, business_id)}
