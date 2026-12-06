"""The reconciliation engine, database half: locks, decisions and the
"No invoice needed" mark. The rules themselves live in the pure half
(services/reconciliation.py); this module loads its views and stores the
results.

Locking: the invoice row, THEN the transaction row, `SELECT ... FOR UPDATE`,
in every path that takes both (a different order could deadlock). Sums are
read after the locks, so they include whatever a racing request committed
first. invoices.amount_matched is recomputed from the confirmed matches,
never incremented, and never trusted for the allocation check.

Functions flush but never commit: the caller commits, which releases the
locks. Errors are ReconciliationError subclasses, which the routes turn into
404, 422 or 409.
"""

import dataclasses
import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import exists, func, select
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


def invoice_view(db: Session, invoice: Invoice) -> engine.InvoiceView:
    """`matched` is the sum of the confirmed matches, not the stored column."""
    return engine.InvoiceView(
        id=invoice.id,
        direction=invoice.direction.value,
        currency=invoice.currency,
        total=invoice.total,
        matched=_confirmed_sum(db, ReconciliationMatch.invoice_id, invoice.id),
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        counterparty_normalized=db.scalar(
            select(Counterparty.normalized_name).where(
                Counterparty.id == invoice.counterparty_id
            )
        ),
    )


def transaction_view(db: Session, txn: Transaction) -> engine.TransactionView:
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
        allocated=_confirmed_sum(db, ReconciliationMatch.transaction_id, txn.id),
    )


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
