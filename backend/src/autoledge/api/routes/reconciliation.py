"""Reconciliation of one business's invoices and bank transactions. Any member.

GET    /businesses/{business_id}/reconciliation/summary      counts and open amounts
POST   /businesses/{business_id}/reconciliation/matches      confirm or reject a pair
DELETE /businesses/{business_id}/reconciliation/matches/{id} unmatch (delete a decision)
POST   /businesses/{business_id}/transactions/{id}/no-invoice   mark "No invoice needed"
DELETE /businesses/{business_id}/transactions/{id}/no-invoice   clear the mark

Payable invoices are paid by money out (Plaid amount > 0) and receivable
invoices by money in (amount < 0). Only decisions are stored; everything else
here is computed when asked.
"""

import uuid
from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autoledge.api.deps import CurrentBusiness, CurrentUser, DbSession
from autoledge.api.routers import business_router
from autoledge.api.routes.transactions import transaction_response
from autoledge.models import (
    FinancialAccount,
    Invoice,
    InvoiceDirection,
    ReconciliationStatus,
    Transaction,
)
from autoledge.schemas.reconciliation import (
    CurrencyAmounts,
    InvoiceCounts,
    MatchCreate,
    MatchResponse,
    ReconciliationSummary,
    TransactionCounts,
)
from autoledge.schemas.transaction import TransactionResponse
from autoledge.services import reconciliation_store as store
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


# --- decisions ----------------------------------------------------------------


def _http_error(exc: store.ReconciliationError) -> HTTPException:
    code = {
        store.NotFoundError: status.HTTP_404_NOT_FOUND,
        store.InvalidError: status.HTTP_422_UNPROCESSABLE_CONTENT,
        store.ConflictError: status.HTTP_409_CONFLICT,
    }[type(exc)]
    return HTTPException(code, detail=exc.message)


@router.post("/reconciliation/matches", status_code=status.HTTP_201_CREATED)
def create_match(
    body: MatchCreate, ctx: CurrentBusiness, user: CurrentUser, db: DbSession
) -> MatchResponse:
    """Confirm or reject a pair. A confirmation allocates `amount` of the
    transaction to the invoice (by default as much as both have left) and
    updates the invoice's amount_matched."""
    try:
        match = store.decide(
            db,
            ctx.business.id,
            user.id,
            body.invoice_id,
            body.transaction_id,
            body.decision,
            body.amount,
            body.source,
        )
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    db.commit()
    return MatchResponse.model_validate(match)


@router.delete(
    "/reconciliation/matches/{match_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_match(match_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession) -> Response:
    """Unmatch: delete the decision, confirmed or rejected. Works for a match
    whose transaction the bank removed."""
    try:
        store.unmatch(db, ctx.business.id, match_id)
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- No invoice needed --------------------------------------------------------


def _transaction(db: Session, txn: Transaction) -> TransactionResponse:
    account = db.get_one(FinancialAccount, txn.account_id)
    return transaction_response(txn, account.name, account.mask)


@router.post("/transactions/{transaction_id}/no-invoice")
def mark_no_invoice(
    transaction_id: uuid.UUID, ctx: CurrentBusiness, user: CurrentUser, db: DbSession
) -> TransactionResponse:
    """Mark a posted transaction as never having an invoice (a bank fee, a
    transfer). Refused while it has a confirmed match. Marking twice is fine."""
    try:
        txn = store.mark_no_invoice(db, ctx.business.id, user.id, transaction_id)
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    db.commit()
    return _transaction(db, txn)


@router.delete("/transactions/{transaction_id}/no-invoice")
def unmark_no_invoice(
    transaction_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession
) -> TransactionResponse:
    """Clear the mark, so the transaction can be matched again. Clearing an
    unmarked transaction is fine."""
    try:
        txn = store.unmark_no_invoice(db, ctx.business.id, transaction_id)
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    db.commit()
    return _transaction(db, txn)
