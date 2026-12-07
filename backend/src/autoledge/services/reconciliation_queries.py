"""SQL building blocks shared by the invoice, transaction and reconciliation
routes: the overdue flag, each transaction's confirmed allocation and its
derived reconciliation status. Expressions only: nothing here runs a query.
"""

import enum
import uuid

from sqlalchemy import ColumnElement, Subquery, and_, case, func, select

from autoledge.models import (
    Invoice,
    MatchStatus,
    ReconciliationMatch,
    ReconciliationStatus,
    Transaction,
)


class TransactionStatus(enum.StrEnum):
    """A transaction's reconciliation status. Derived, never stored; null
    while the transaction is pending."""

    UNMATCHED = "unmatched"
    PARTIAL = "partial"
    MATCHED = "matched"
    NO_INVOICE_NEEDED = "no_invoice_needed"


def overdue() -> ColumnElement[bool]:
    """Due before today (the database's current_date, UTC on Supabase) and
    not fully matched. False when there is no due date."""
    return and_(
        Invoice.due_date.is_not(None),
        Invoice.due_date < func.current_date(),
        Invoice.reconciliation_status != ReconciliationStatus.MATCHED,
    )


def confirmed_allocations(business_id: uuid.UUID) -> Subquery:
    """(transaction_id, allocated): the sum of each of the business's
    transactions' confirmed match amounts. Outer-join it on transaction_id;
    a transaction with no confirmed match has no row (use allocated()).
    """
    return (
        select(
            ReconciliationMatch.transaction_id,
            func.sum(ReconciliationMatch.amount).label("allocated"),
        )
        .where(
            ReconciliationMatch.business_id == business_id,
            ReconciliationMatch.status == MatchStatus.CONFIRMED,
        )
        .group_by(ReconciliationMatch.transaction_id)
        .subquery("confirmed_allocations")
    )


def allocated(allocations: Subquery) -> ColumnElement:
    """The transaction's confirmed allocation, 0 when it has none."""
    return func.coalesce(allocations.c.allocated, 0)


def unallocated(allocations: Subquery) -> ColumnElement:
    """abs(amount) minus the confirmed allocation, never below 0 (it could
    only go below if the bank lowered the amount after matching, which
    Needs attention reports)."""
    return func.greatest(func.abs(Transaction.amount) - allocated(allocations), 0)


def transaction_status(allocations: Subquery) -> ColumnElement:
    """TransactionStatus as text, or null while pending. A marked transaction
    has no confirmed match by rule, so checking the mark first is safe."""
    amount_allocated = allocated(allocations)
    return case(
        (Transaction.pending, None),
        (
            Transaction.no_invoice_marked_at.is_not(None),
            TransactionStatus.NO_INVOICE_NEEDED.value,
        ),
        (amount_allocated == 0, TransactionStatus.UNMATCHED.value),
        (
            amount_allocated < func.abs(Transaction.amount),
            TransactionStatus.PARTIAL.value,
        ),
        else_=TransactionStatus.MATCHED.value,
    )
