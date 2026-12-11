"""Reconciliation of one business's invoices and bank transactions. Any member.

Under /businesses/{business_id}:

GET    /reconciliation/summary              counts and open amounts
GET    /reconciliation/suggestions          suggested pairs, best first
GET    /invoices/{id}/candidates            transactions to match by hand
GET    /transactions/{id}/candidates        invoices to match by hand
POST   /reconciliation/matches              confirm or reject a pair
DELETE /reconciliation/matches/{id}         unmatch (delete a decision)
POST   /transactions/{id}/no-invoice        mark "No invoice needed"
DELETE /transactions/{id}/no-invoice        clear the mark
GET    /reconciliation/needs-attention      confirmed matches no longer true

Payable invoices are paid by money out (Plaid amount > 0) and receivable
invoices by money in (amount < 0). Only decisions are stored; everything else
here is computed when asked. Suggestions are the whole list, recomputed on
each request (three queries over the open invoices and transactions): fine
for one small business.

Needs attention is computed the same way, from the transactions as of the last
sync: a confirmed match is listed when the bank later removed or changed its
transaction. The only fix is to unmatch it.
"""

import datetime as dt
import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Annotated

from fastapi import HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autoledge.api.deps import CurrentBusiness, CurrentUser, DbSession
from autoledge.api.pagination import (
    decode_suggestion_cursor,
    encode_suggestion_cursor,
)
from autoledge.api.routers import business_router
from autoledge.api.routes.transactions import (
    transaction_responses,
    transactions_query,
)
from autoledge.models import (
    Invoice,
    InvoiceDirection,
    ReconciliationStatus,
    Transaction,
)
from autoledge.schemas.reconciliation import (
    CurrencyAmounts,
    ExistingMatch,
    InvoiceCandidate,
    InvoiceCandidateList,
    InvoiceCounts,
    MatchCreate,
    MatchResponse,
    NeedsAttentionInvoice,
    NeedsAttentionItem,
    NeedsAttentionList,
    NeedsAttentionTransaction,
    ReasonResponse,
    ReconciliationSummary,
    SuggestionInvoice,
    SuggestionPage,
    SuggestionResponse,
    SuggestionTransaction,
    TransactionCandidate,
    TransactionCandidateList,
    TransactionCounts,
)
from autoledge.schemas.transaction import TransactionResponse
from autoledge.services import discrepancy_store
from autoledge.services import reconciliation_store as store
from autoledge.services.reconciliation import Score, suggestion_sort_key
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

    remaining = Invoice.total - Invoice.amount_matched - Invoice.amount_written_off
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
    """Eleven queries, whatever the amount of data: four for the counts and
    amounts, three for the suggestion list, one for needs attention, three for
    the open discrepancies."""
    return ReconciliationSummary(
        invoices=_invoice_counts(db, business_id),
        transactions=_transaction_counts(db, business_id),
        open_suggestions=len(store.suggestions(db, business_id).items),
        needs_attention=len(store.needs_attention_ids(db, business_id)),
        open_discrepancies=len(
            discrepancy_store.open_discrepancies(
                db, business_id, dt.datetime.now(dt.UTC).date()
            ).items
        ),
        amounts=_amounts(db, business_id),
    )


@router.get("/reconciliation/summary")
def get_summary(ctx: CurrentBusiness, db: DbSession) -> ReconciliationSummary:
    """Invoice and transaction counts by status, the number of open
    suggestions and of matches needing attention, and the open amounts per
    currency. Transaction counts cover live transactions only."""
    return build_summary(db, ctx.business.id)


# --- suggestions and candidates -----------------------------------------------


def _invoice_out(row: store.InvoiceRow) -> SuggestionInvoice:
    invoice = row.invoice
    return SuggestionInvoice(
        id=invoice.id,
        invoice_number=invoice.invoice_number,
        counterparty_name=row.counterparty_name,
        direction=invoice.direction,
        currency=invoice.currency,
        total=invoice.total,
        remaining=row.view.remaining,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
    )


def _transaction_out(row: store.TransactionRow) -> SuggestionTransaction:
    txn = row.txn
    return SuggestionTransaction(
        id=txn.id,
        date=txn.date,
        amount=txn.amount,
        currency=txn.currency,
        description=txn.description,
        merchant_name=txn.merchant_name,
        remaining=max(row.view.remaining, ZERO),
    )


def _reasons(score: Score) -> list[ReasonResponse]:
    return [
        ReasonResponse(code=r.code, points=r.points, detail=r.detail)
        for r in score.reasons
    ]


def _existing(candidate: store.Candidate) -> ExistingMatch | None:
    match = candidate.existing_match
    return ExistingMatch.model_validate(match) if match else None


@router.get("/reconciliation/suggestions")
def list_suggestions(
    ctx: CurrentBusiness,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
) -> SuggestionPage:
    """Pairs worth confirming, best first: eligible, undecided, scoring at
    least 70, each invoice and transaction at most once. Pass `next_cursor`
    back as `cursor` for the next page; a cursor stays valid after decisions
    (the page simply starts after its position)."""
    after = decode_suggestion_cursor(cursor) if cursor else None
    found = store.suggestions(db, ctx.business.id)
    items = found.items
    if after is not None:
        items = [s for s in items if suggestion_sort_key(s) > after]
    page = items[:limit]
    return SuggestionPage(
        items=[
            SuggestionResponse(
                invoice=_invoice_out(found.invoices[s.invoice_id]),
                transaction=_transaction_out(found.transactions[s.transaction_id]),
                amount=s.amount,
                score=s.score.points,
                reasons=_reasons(s.score),
            )
            for s in page
        ],
        next_cursor=(
            encode_suggestion_cursor(suggestion_sort_key(page[-1]))
            if len(items) > limit
            else None
        ),
    )


@router.get("/invoices/{invoice_id}/candidates")
def list_invoice_candidates(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession
) -> TransactionCandidateList:
    """Transactions that could pay this invoice, best first, at most 50:
    every eligible one with something left, whatever its score, plus those
    already decided about (so a rejection can be undone)."""
    try:
        candidates = store.invoice_candidates(db, ctx.business.id, invoice_id)
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    return TransactionCandidateList(
        items=[
            TransactionCandidate(
                transaction=_transaction_out(c.row),
                score=c.score.points,
                reasons=_reasons(c.score),
                suggested_amount=c.suggested_amount,
                existing_match=_existing(c),
            )
            for c in candidates
        ]
    )


@router.get("/transactions/{transaction_id}/candidates")
def list_transaction_candidates(
    transaction_id: uuid.UUID, ctx: CurrentBusiness, db: DbSession
) -> InvoiceCandidateList:
    """Invoices this transaction could pay, best first, at most 50, on the
    same rules. 404 for a removed transaction."""
    try:
        candidates = store.transaction_candidates(db, ctx.business.id, transaction_id)
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    return InvoiceCandidateList(
        items=[
            InvoiceCandidate(
                invoice=_invoice_out(c.row),
                score=c.score.points,
                reasons=_reasons(c.score),
                suggested_amount=c.suggested_amount,
                existing_match=_existing(c),
            )
            for c in candidates
        ]
    )


@router.get("/reconciliation/needs-attention")
def list_needs_attention(ctx: CurrentBusiness, db: DbSession) -> NeedsAttentionList:
    """Confirmed matches whose transaction the bank removed or changed since,
    newest decision first, each with its reasons. Only as fresh as the last
    sync. Unmatch one to clear it."""
    rows = store.needs_attention_matches(db, ctx.business.id)
    return NeedsAttentionList(
        items=[
            NeedsAttentionItem(
                match_id=row.match.id,
                amount=row.match.amount,
                decided_at=row.match.decided_at,
                reasons=row.reasons,
                invoice=NeedsAttentionInvoice(
                    id=row.invoice.id,
                    invoice_number=row.invoice.invoice_number,
                    counterparty_name=row.counterparty_name,
                    direction=row.invoice.direction,
                    currency=row.invoice.currency,
                    total=row.invoice.total,
                ),
                transaction=NeedsAttentionTransaction.model_validate(
                    row.txn, from_attributes=True
                ),
            )
            for row in rows
        ],
        total=len(rows),
    )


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
    """The transaction as the transaction list shows it."""
    row = db.execute(
        transactions_query(txn.business_id).where(Transaction.id == txn.id)
    ).one()
    return transaction_responses(db, [row])[0]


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
