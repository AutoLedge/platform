"""Bank transactions of one business.

GET /businesses/{business_id}/transactions          member: live transactions,
                                                    newest first, filtered and
                                                    paginated
GET /businesses/{business_id}/transactions/counts   member: how many the list
                                                    would show under each status
                                                    tab, with the same filters

Only live rows: every query filters removed_at IS NULL (soft-deleted rows stay
in the table for reconciliation history, never in this list).

Each row carries its reconciliation status, matched amount and the invoices it
pays (confirmed matches only). A page costs two queries whatever its size: the
rows, then the invoices of the whole page. The counts cost one. Both apply
their filters through apply_transaction_filters, so they can't disagree.
"""

import datetime as dt
import uuid
from collections import defaultdict
from collections.abc import Sequence
from typing import Annotated

from fastapi import HTTPException, Query, status
from sqlalchemy import Row, Select, exists, func, or_, select, tuple_
from sqlalchemy.orm import Session

from autoledge.api.deps import CurrentBusiness, DbSession
from autoledge.api.pagination import decode_cursor, encode_cursor, like_pattern
from autoledge.api.routers import business_router
from autoledge.models import (
    Counterparty,
    FinancialAccount,
    Invoice,
    MatchStatus,
    ReconciliationMatch,
    Transaction,
)
from autoledge.schemas.transaction import (
    ReconciliationFilter,
    TransactionInvoice,
    TransactionPage,
    TransactionResponse,
    TransactionTabCounts,
)
from autoledge.services.reconciliation_queries import (
    TransactionStatus,
    allocated,
    confirmed_allocations,
    transaction_status,
)

router = business_router(tags=["transactions"])

# Shared by the list and the counts, so their parameters can't drift.
DateFrom = Annotated[dt.date | None, Query(alias="from")]
DateTo = Annotated[dt.date | None, Query(alias="to")]
SearchText = Annotated[str | None, Query(min_length=1, max_length=100)]


def transactions_query(business_id: uuid.UUID) -> Select:
    """The business's live transactions as rows of (Transaction, account
    name, account mask, reconciliation status, matched amount), for
    transaction_responses. Add filters and order to it."""
    allocations = confirmed_allocations(business_id)
    return (
        select(
            Transaction,
            FinancialAccount.name,
            FinancialAccount.mask,
            transaction_status(allocations).label("reconciliation_status"),
            allocated(allocations).label("matched_amount"),
        )
        .join(FinancialAccount, FinancialAccount.id == Transaction.account_id)
        .outerjoin(allocations, allocations.c.transaction_id == Transaction.id)
        .where(
            Transaction.business_id == business_id,
            Transaction.removed_at.is_(None),
        )
    )


def _invoices_by_transaction(
    db: Session, transaction_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[TransactionInvoice]]:
    """The invoices each transaction pays (confirmed matches), in one query."""
    by_transaction: dict[uuid.UUID, list[TransactionInvoice]] = defaultdict(list)
    if not transaction_ids:
        return by_transaction
    rows = db.execute(
        select(
            ReconciliationMatch.transaction_id,
            ReconciliationMatch.id,
            ReconciliationMatch.invoice_id,
            Invoice.invoice_number,
            Counterparty.name,
            ReconciliationMatch.amount,
        )
        .join(Invoice, Invoice.id == ReconciliationMatch.invoice_id)
        .join(Counterparty, Counterparty.id == Invoice.counterparty_id)
        .where(
            ReconciliationMatch.transaction_id.in_(transaction_ids),
            ReconciliationMatch.status == MatchStatus.CONFIRMED,
        )
        .order_by(ReconciliationMatch.decided_at, ReconciliationMatch.id)
    ).all()
    for txn_id, match_id, invoice_id, number, name, amount in rows:
        by_transaction[txn_id].append(
            TransactionInvoice(
                match_id=match_id,
                invoice_id=invoice_id,
                invoice_number=number,
                counterparty_name=name,
                amount=amount,
            )
        )
    return by_transaction


def transaction_responses(
    db: Session, rows: Sequence[Row]
) -> list[TransactionResponse]:
    """Responses for rows of transactions_query, with one more query for the
    invoices they pay."""
    invoices = _invoices_by_transaction(db, [row[0].id for row in rows])
    responses = []
    for txn, account_name, account_mask, status_, matched_amount in rows:
        responses.append(
            TransactionResponse(
                id=txn.id,
                account_id=txn.account_id,
                account_name=account_name,
                account_mask=account_mask,
                amount=txn.amount,
                currency=txn.currency,
                date=txn.date,
                pending=txn.pending,
                description=txn.description,
                merchant_name=txn.merchant_name,
                category=txn.category,
                reconciliation_status=status_,
                matched_amount=matched_amount,
                invoices=invoices.get(txn.id, []),
                no_invoice_marked_at=txn.no_invoice_marked_at,
            )
        )
    return responses


def apply_transaction_filters(
    query: Select,
    business_id: uuid.UUID,
    *,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    account_id: uuid.UUID | None = None,
    pending: bool | None = None,
    reconciliation: ReconciliationFilter | None = None,
    q: str | None = None,
    invoice_id: uuid.UUID | None = None,
) -> Select:
    """The list's filters on a transactions_query: what the list and the
    counts share. 422 when `from` is after `to`."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="'from' must be on or before 'to'",
        )

    if date_from:
        query = query.where(Transaction.date >= date_from)
    if date_to:
        query = query.where(Transaction.date <= date_to)
    if account_id:
        query = query.where(Transaction.account_id == account_id)
    if pending is not None:
        query = query.where(Transaction.pending.is_(pending))
    if reconciliation == ReconciliationFilter.PENDING:
        query = query.where(Transaction.pending.is_(True))
    elif reconciliation is not None:
        query = query.where(
            query.selected_columns.reconciliation_status == reconciliation.value
        )
    if q:
        pattern = like_pattern(q)
        query = query.where(
            or_(
                Transaction.description.ilike(pattern, escape="\\"),
                Transaction.merchant_name.ilike(pattern, escape="\\"),
            )
        )
    if invoice_id:
        # A filter only: order, paging and the `invoices` field stay as they are.
        query = query.where(
            exists().where(
                ReconciliationMatch.transaction_id == Transaction.id,
                ReconciliationMatch.invoice_id == invoice_id,
                ReconciliationMatch.status == MatchStatus.CONFIRMED,
                ReconciliationMatch.business_id == business_id,
            )
        )
    return query


@router.get("/transactions")
def list_transactions(
    ctx: CurrentBusiness,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    account_id: uuid.UUID | None = None,
    pending: bool | None = None,
    reconciliation: ReconciliationFilter | None = None,
    q: SearchText = None,
    invoice_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> TransactionPage:
    """The business's live transactions, newest first (date, then id).

    `from` / `to` are inclusive dates; `q` is a case-insensitive substring of
    the description or merchant name; `reconciliation` is a reconciliation
    status, or `pending`; `invoice_id` keeps the transactions confirmed as
    paying that invoice (an unknown or another business's invoice gives an
    empty page, not a 404). Pass `next_cursor` back as `cursor` for the next
    page.
    """
    query = apply_transaction_filters(
        transactions_query(ctx.business.id),
        ctx.business.id,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        pending=pending,
        reconciliation=reconciliation,
        q=q,
        invoice_id=invoice_id,
    )
    if cursor:
        cursor_date, cursor_id = decode_cursor(cursor)
        query = query.where(
            tuple_(Transaction.date, Transaction.id) < (cursor_date, cursor_id)
        )

    rows = db.execute(
        query.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(limit + 1)
    ).all()
    more = len(rows) > limit
    rows = rows[:limit]

    items = transaction_responses(db, rows)
    last = rows[-1][0] if more else None
    return TransactionPage(
        items=items,
        next_cursor=encode_cursor(last.date, last.id) if last else None,
    )


@router.get("/transactions/counts")
def count_transactions(
    ctx: CurrentBusiness,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    account_id: uuid.UUID | None = None,
    q: SearchText = None,
    invoice_id: uuid.UUID | None = None,
) -> TransactionTabCounts:
    """How many live transactions the list would show under each status tab
    (and `pending`) with the same filters, in one query. Takes the list's
    filters except the tab, `limit` and `cursor`. `total` is every tab
    together. The reconciliation summary stays whole-business."""
    rows = apply_transaction_filters(
        transactions_query(ctx.business.id),
        ctx.business.id,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        q=q,
        invoice_id=invoice_id,
    )
    filtered = rows.with_only_columns(
        rows.selected_columns.reconciliation_status, Transaction.pending
    ).subquery()
    status_ = filtered.c.reconciliation_status
    row = db.execute(
        select(
            func.count(),
            *(func.count().filter(status_ == s.value) for s in TransactionStatus),
            # The same rule as the list's pending tab.
            func.count().filter(filtered.c.pending.is_(True)),
        )
    ).one()
    by_status = dict(zip([s.value for s in TransactionStatus], row[1:-1], strict=True))
    return TransactionTabCounts(total=row[0], **by_status, pending=row[-1])
