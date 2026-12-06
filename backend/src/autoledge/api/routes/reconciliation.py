"""Reconciliation of one business's invoices and bank transactions. Any member.

GET /businesses/{business_id}/reconciliation/summary   counts and open amounts

Payable invoices are paid by money out (Plaid amount > 0) and receivable
invoices by money in (amount < 0). Only decisions are stored; everything else
here is computed when asked.
"""

import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autoledge.api.deps import CurrentBusiness, DbSession
from autoledge.api.routers import business_router
from autoledge.models import (
    Invoice,
    InvoiceDirection,
    ReconciliationStatus,
    Transaction,
)
from autoledge.schemas.reconciliation import (
    CurrencyAmounts,
    InvoiceCounts,
    ReconciliationSummary,
    TransactionCounts,
)
from autoledge.services.reconciliation_queries import (
    TransactionStatus,
    confirmed_allocations,
    overdue,
    transaction_status,
    unallocated,
)

router = business_router(tags=["reconciliation"])

ZERO = Decimal("0")


def _invoice_counts(db: Session, business_id: uuid.UUID) -> InvoiceCounts:
    status = Invoice.reconciliation_status
    row = db.execute(
        select(
            func.count(),
            func.count().filter(status == ReconciliationStatus.UNMATCHED),
            func.count().filter(status == ReconciliationStatus.PARTIAL),
            func.count().filter(status == ReconciliationStatus.MATCHED),
            func.count().filter(overdue()),
            func.count().filter(Invoice.direction == InvoiceDirection.PAYABLE),
            func.count().filter(Invoice.direction == InvoiceDirection.RECEIVABLE),
        ).where(Invoice.business_id == business_id)
    ).one()
    total, unmatched, partial, matched, overdue_, payable, receivable = row
    return InvoiceCounts(
        total=total,
        unmatched=unmatched,
        partial=partial,
        matched=matched,
        overdue=overdue_,
        payable=payable,
        receivable=receivable,
    )


def _transaction_counts(db: Session, business_id: uuid.UUID) -> TransactionCounts:
    allocations = confirmed_allocations(business_id)
    statuses = (
        select(transaction_status(allocations).label("status"))
        .select_from(Transaction)
        .outerjoin(allocations, allocations.c.transaction_id == Transaction.id)
        .where(
            Transaction.business_id == business_id,
            Transaction.removed_at.is_(None),
        )
        .subquery()
    )
    status = statuses.c.status
    row = db.execute(
        select(
            *(func.count().filter(status == s.value) for s in TransactionStatus),
            func.count().filter(status.is_(None)),
        )
    ).one()
    counts = dict(zip([s.value for s in TransactionStatus], row[:-1], strict=True))
    return TransactionCounts(**counts, pending=row[-1])


def _amounts(db: Session, business_id: uuid.UUID) -> list[CurrencyAmounts]:
    """Two grouped queries (invoices, transactions), merged by currency."""
    by_currency: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: dict.fromkeys(
            (
                "payables_outstanding",
                "receivables_outstanding",
                "unmatched_money_out",
                "unmatched_money_in",
            ),
            ZERO,
        )
    )

    remaining = Invoice.total - Invoice.amount_matched
    invoice_rows = db.execute(
        select(
            Invoice.currency,
            func.sum(remaining).filter(Invoice.direction == InvoiceDirection.PAYABLE),
            func.sum(remaining).filter(
                Invoice.direction == InvoiceDirection.RECEIVABLE
            ),
        )
        .where(Invoice.business_id == business_id, remaining > 0)
        .group_by(Invoice.currency)
    ).all()
    for currency, payables, receivables in invoice_rows:
        by_currency[currency]["payables_outstanding"] = payables or ZERO
        by_currency[currency]["receivables_outstanding"] = receivables or ZERO

    # Posted, live, unmarked transactions with a currency: the ones that can
    # still be matched. Pending, marked and currency-less ones are left out.
    allocations = confirmed_allocations(business_id)
    open_amount = unallocated(allocations)
    transaction_rows = db.execute(
        select(
            Transaction.currency,
            func.sum(open_amount).filter(Transaction.amount > 0),
            func.sum(open_amount).filter(Transaction.amount < 0),
        )
        .outerjoin(allocations, allocations.c.transaction_id == Transaction.id)
        .where(
            Transaction.business_id == business_id,
            Transaction.removed_at.is_(None),
            Transaction.pending.is_(False),
            Transaction.no_invoice_marked_at.is_(None),
            Transaction.currency.is_not(None),
            open_amount > 0,
        )
        .group_by(Transaction.currency)
    ).all()
    for currency, money_out, money_in in transaction_rows:
        by_currency[currency]["unmatched_money_out"] = money_out or ZERO
        by_currency[currency]["unmatched_money_in"] = money_in or ZERO

    return [
        CurrencyAmounts(currency=currency, **amounts)
        for currency, amounts in sorted(by_currency.items())
    ]


def build_summary(db: Session, business_id: uuid.UUID) -> ReconciliationSummary:
    """Four queries, whatever the amount of data."""
    return ReconciliationSummary(
        invoices=_invoice_counts(db, business_id),
        transactions=_transaction_counts(db, business_id),
        amounts=_amounts(db, business_id),
    )


@router.get("/reconciliation/summary")
def get_summary(ctx: CurrentBusiness, db: DbSession) -> ReconciliationSummary:
    """Invoice and transaction counts by status, and the open amounts per
    currency. Transaction counts cover live transactions only."""
    return build_summary(db, ctx.business.id)
