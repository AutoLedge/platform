"""Small helpers that create rows through a given session."""

import json
import uuid

from sqlalchemy import text

from autoledge.models import Business, BusinessMembership, MembershipRole, User


def make_user(session, *, email=None, full_name="Test User") -> User:
    """Insert into auth.users; the sign-up trigger creates the profile row."""
    user_id = uuid.uuid4()
    session.execute(
        text(
            "insert into auth.users (id, email, raw_user_meta_data) "
            "values (:id, :email, cast(:meta as jsonb))"
        ),
        {
            "id": user_id,
            "email": email or f"{user_id}@example.test",
            "meta": json.dumps({"full_name": full_name}),
        },
    )
    session.flush()
    user = session.get(User, user_id)
    assert user is not None, "the sign-up trigger did not create a profile"
    return user


def make_business(session, owner: User, name="Test Co") -> Business:
    business = Business(name=name)
    session.add(business)
    session.flush()
    session.add(
        BusinessMembership(
            business_id=business.id, user_id=owner.id, role=MembershipRole.OWNER
        )
    )
    session.flush()
    return business


def add_member(
    session, business: Business, user: User, role=MembershipRole.MEMBER
) -> BusinessMembership:
    membership = BusinessMembership(business_id=business.id, user_id=user.id, role=role)
    session.add(membership)
    session.flush()
    return membership
