"""Businesses the signed-in user belongs to.

router         /businesses              list mine, create one (user_router)
scoped_router  /businesses/{business_id} one business I'm a member of
                                        (business_router: 404 otherwise)
"""

from fastapi import status
from sqlalchemy import select

from autoledge.api.deps import CurrentBusiness, CurrentUser, DbSession, OwnerBusiness
from autoledge.api.routers import business_router, user_router
from autoledge.models import Business, BusinessMembership, MembershipRole
from autoledge.schemas.business import (
    BusinessCreate,
    BusinessResponse,
    BusinessUpdate,
)

router = user_router(prefix="/businesses", tags=["businesses"])
scoped_router = business_router(tags=["businesses"])


def _response(business: Business, role: MembershipRole) -> BusinessResponse:
    return BusinessResponse(
        id=business.id, name=business.name, currency=business.currency, role=role
    )


@router.get("")
def list_my_businesses(user: CurrentUser, db: DbSession) -> list[BusinessResponse]:
    rows = db.execute(
        select(Business, BusinessMembership.role)
        .join(BusinessMembership, BusinessMembership.business_id == Business.id)
        .where(BusinessMembership.user_id == user.id)
        .order_by(Business.created_at, Business.id)
    ).all()
    return [_response(business, role) for business, role in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_business(
    body: BusinessCreate, user: CurrentUser, db: DbSession
) -> BusinessResponse:
    """Create a business with the caller as its owner, in one transaction."""
    business = Business(name=body.name, currency=body.currency)
    db.add(business)
    db.flush()  # assigns business.id (server-generated)
    db.add(
        BusinessMembership(
            business_id=business.id,
            user_id=user.id,
            role=MembershipRole.OWNER,
        )
    )
    response = _response(business, MembershipRole.OWNER)
    db.commit()  # business and owner membership together, or neither
    return response


@scoped_router.get("")
def get_business(ctx: CurrentBusiness) -> BusinessResponse:
    return _response(ctx.business, ctx.role)


@scoped_router.patch("")
def update_business(
    body: BusinessUpdate, ctx: OwnerBusiness, db: DbSession
) -> BusinessResponse:
    """Change the name, the currency or both: only the fields sent. Owner
    only: members get 403, non-members 404. A new currency changes display
    and defaults only; nothing already stored is converted."""
    for field in body.model_fields_set:
        setattr(ctx.business, field, getattr(body, field))
    response = _response(ctx.business, ctx.role)
    db.commit()
    return response
