"""Discrepancies between a business's invoices and bank transactions. Any
member.

Under /businesses/{business_id}:

GET    /discrepancies                  open discrepancies, most severe first
GET    /discrepancies/resolutions      the decisions made: the audit trail
POST   /discrepancies/{key}/resolve    resolve one (a write-off settles it)
POST   /discrepancies/{key}/reopen     undo a decision

Discrepancies are computed on each request from the current invoices and
transactions (services/discrepancies.py); only the decisions are stored.
"""

import datetime as dt
from typing import Annotated

from fastapi import Query, Response, status
from sqlalchemy import select

from autoledge.api.deps import CurrentBusiness, CurrentUser, DbSession
from autoledge.api.routers import business_router
from autoledge.api.routes.reconciliation import (
    _http_error,
    _invoice_out,
    _transaction_out,
)
from autoledge.models import DiscrepancyResolution, ResolutionAction, User
from autoledge.schemas.discrepancy import (
    DiscrepancyKind,
    DiscrepancyList,
    DiscrepancyResponse,
    ResolutionList,
    ResolutionResponse,
    ResolveRequest,
    Severity,
)
from autoledge.services import discrepancy_store
from autoledge.services import reconciliation_store as store

router = business_router(tags=["discrepancies"])


def today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


@router.get("/discrepancies")
def list_discrepancies(
    ctx: CurrentBusiness,
    db: DbSession,
    kind: Annotated[DiscrepancyKind | None, Query()] = None,
    severity: Annotated[Severity | None, Query()] = None,
) -> DiscrepancyList:
    """The open discrepancies with the invoices and transactions they name.
    by_severity counts them all, before the filters."""
    found = discrepancy_store.open_discrepancies(db, ctx.business.id, today())
    by_severity = dict.fromkeys(("high", "medium", "low"), 0)
    for item in found.items:
        by_severity[item.severity] += 1
    items = [
        DiscrepancyResponse(
            key=item.key,
            kind=item.kind,
            severity=item.severity,
            amount=item.amount,
            currency=item.currency,
            days=item.days,
            detail=item.detail,
            invoices=[_invoice_out(found.invoices[i]) for i in item.invoice_ids],
            transactions=[
                _transaction_out(found.transactions[t]) for t in item.transaction_ids
            ],
            actions=sorted(discrepancy_store.ACTIONS[item.kind])
            + [ResolutionAction.DISMISS],
        )
        for item in found.items
        if (kind is None or item.kind == kind)
        and (severity is None or item.severity == severity)
    ]
    return DiscrepancyList(items=items, total=len(items), by_severity=by_severity)


@router.get("/discrepancies/resolutions")
def list_resolutions(ctx: CurrentBusiness, db: DbSession) -> ResolutionList:
    """Every decision, newest first, with who made it."""
    rows = db.execute(
        select(DiscrepancyResolution, User.full_name, User.email)
        .outerjoin(User, User.id == DiscrepancyResolution.resolved_by)
        .where(DiscrepancyResolution.business_id == ctx.business.id)
        .order_by(DiscrepancyResolution.resolved_at.desc(), DiscrepancyResolution.id)
    ).all()
    return ResolutionList(
        items=[
            ResolutionResponse(
                key=r.key,
                kind=r.kind,
                action=r.action,
                amount=r.amount,
                currency=r.currency,
                invoice_id=r.invoice_id,
                note=r.note,
                resolved_by=r.resolved_by,
                resolved_by_name=name or email,
                resolved_at=r.resolved_at,
            )
            for r, name, email in rows
        ]
    )


@router.post("/discrepancies/{key}/resolve", status_code=status.HTTP_201_CREATED)
def resolve_discrepancy(
    key: str,
    body: ResolveRequest,
    ctx: CurrentBusiness,
    user: CurrentUser,
    db: DbSession,
) -> ResolutionResponse:
    """Record a decision. 404 when the key isn't an open discrepancy, 422 for
    an action that doesn't fit its kind or a dismiss without a note."""
    try:
        resolution = discrepancy_store.resolve(
            db,
            ctx.business.id,
            key,
            body.action,
            body.note,
            user.id,
            today(),
            body.amount,
        )
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    db.commit()
    return ResolutionResponse(
        key=resolution.key,
        kind=resolution.kind,
        action=resolution.action,
        amount=resolution.amount,
        currency=resolution.currency,
        invoice_id=resolution.invoice_id,
        note=resolution.note,
        resolved_by=resolution.resolved_by,
        resolved_by_name=user.full_name or user.email,
        resolved_at=resolution.resolved_at,
    )


@router.post("/discrepancies/{key}/reopen", status_code=status.HTTP_204_NO_CONTENT)
def reopen_discrepancy(key: str, ctx: CurrentBusiness, db: DbSession) -> Response:
    """Undo the decision about `key`; a write-off is taken back."""
    try:
        discrepancy_store.reopen(db, ctx.business.id, key)
    except store.ReconciliationError as exc:
        raise _http_error(exc) from None
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
