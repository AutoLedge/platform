"""Counterparties (vendors and customers) of one business. Any member.

GET /businesses/{business_id}/counterparties   autocomplete by name

Counterparties are created by the invoice endpoints (get-or-create by
normalised name) and never deleted when their last invoice goes.
"""

from typing import Annotated

from fastapi import Query
from sqlalchemy import select

from autoledge.api.deps import CurrentBusiness, DbSession
from autoledge.api.pagination import like_pattern
from autoledge.api.routers import business_router
from autoledge.models import Counterparty
from autoledge.schemas.invoice import CounterpartyResponse
from autoledge.services.counterparties import normalize_name

router = business_router(tags=["counterparties"])


@router.get("/counterparties")
def list_counterparties(
    ctx: CurrentBusiness,
    db: DbSession,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[CounterpartyResponse]:
    """The business's counterparties by name. `q` matches anywhere in the name,
    ignoring case, accents, punctuation and legal forms ("Ltd", "Inc")."""
    query = select(Counterparty.id, Counterparty.name).where(
        Counterparty.business_id == ctx.business.id
    )
    if q:
        searched = normalize_name(q)
        if not searched:  # only punctuation: nothing to search for
            return []
        pattern = like_pattern(searched)
        query = query.where(Counterparty.normalized_name.ilike(pattern, escape="\\"))
    rows = db.execute(query.order_by(Counterparty.name, Counterparty.id).limit(limit))
    return [CounterpartyResponse(id=row.id, name=row.name) for row in rows]
