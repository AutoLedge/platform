"""Counterparties (vendors and customers) of one business. Any member.

GET /businesses/{business_id}/counterparties                    autocomplete by name
GET /businesses/{business_id}/counterparties/{counterparty_id}  one counterparty

Both return each counterparty's invoice count: all its invoices, or only one
direction's with `direction`. Counterparties are created by the invoice
endpoints (get-or-create by normalised name) and never deleted when their last
invoice goes, so a count of 0 is normal.
"""

import uuid
from typing import Annotated

from fastapi import HTTPException, Query, status
from sqlalchemy import ScalarSelect, func, select

from autoledge.api.deps import CurrentBusiness, DbSession
from autoledge.api.pagination import like_pattern
from autoledge.api.routers import business_router
from autoledge.models import Counterparty, Invoice, InvoiceDirection
from autoledge.schemas.invoice import CounterpartyResponse
from autoledge.services.counterparties import normalize_name

router = business_router(tags=["counterparties"])

Direction = Annotated[
    InvoiceDirection | None,
    Query(description="Count only this direction's invoices"),
]


def _invoice_count(
    business_id: uuid.UUID, direction: InvoiceDirection | None
) -> ScalarSelect[int]:
    """The counterparty's invoice count, as a correlated subquery: part of the
    same statement as the counterparties, never a query per row. Served by the
    unique index on (business_id, counterparty_id, direction, invoice_number)."""
    count = select(func.count(Invoice.id)).where(
        Invoice.business_id == business_id,
        Invoice.counterparty_id == Counterparty.id,
    )
    if direction is not None:
        count = count.where(Invoice.direction == direction)
    return count.scalar_subquery()


def _counterparties(business_id: uuid.UUID, direction: InvoiceDirection | None):
    return select(
        Counterparty.id,
        Counterparty.name,
        _invoice_count(business_id, direction).label("invoice_count"),
    ).where(Counterparty.business_id == business_id)


def _response(row) -> CounterpartyResponse:
    return CounterpartyResponse(
        id=row.id, name=row.name, invoice_count=row.invoice_count
    )


@router.get("/counterparties")
def list_counterparties(
    ctx: CurrentBusiness,
    db: DbSession,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    direction: Direction = None,
) -> list[CounterpartyResponse]:
    """The business's counterparties by name. `q` matches anywhere in the name,
    ignoring case, accents, punctuation and legal forms ("Ltd", "Inc")."""
    query = _counterparties(ctx.business.id, direction)
    if q:
        searched = normalize_name(q)
        if not searched:  # only punctuation: nothing to search for
            return []
        pattern = like_pattern(searched)
        query = query.where(Counterparty.normalized_name.ilike(pattern, escape="\\"))
    rows = db.execute(query.order_by(Counterparty.name, Counterparty.id).limit(limit))
    return [_response(row) for row in rows]


@router.get("/counterparties/{counterparty_id}")
def get_counterparty(
    counterparty_id: uuid.UUID,
    ctx: CurrentBusiness,
    db: DbSession,
    direction: Direction = None,
) -> CounterpartyResponse:
    """One counterparty of this business. Another business's or an unknown id
    is a 404."""
    row = db.execute(
        _counterparties(ctx.business.id, direction).where(
            Counterparty.id == counterparty_id
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Counterparty not found")
    return _response(row)
