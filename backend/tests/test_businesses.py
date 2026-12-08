"""Business endpoints and /me (N10, N18) on the real app."""

import uuid

import pytest
from sqlalchemy import func, select

from autoledge.models import BusinessMembership, MembershipRole
from tests.factories import add_member, make_business, make_user

TOO_LONG = "x" * 201
BAD_BODIES = {
    "blank name": {"name": "   "},
    "201-character name": {"name": TOO_LONG},
    "extra field owner_id": {"name": "Acme", "owner_id": str(uuid.uuid4())},
    "extra field role": {"name": "Acme", "role": "owner"},
    "extra field id": {"name": "Acme", "id": str(uuid.uuid4())},
}


# --- GET /me -----------------------------------------------------------------


def test_me_returns_the_profile_and_nothing_else(client, db_session, headers_for):
    user = make_user(db_session, email="me@example.test", full_name="Ada Lovelace")
    response = client.get("/me", headers=headers_for(user))
    assert response.status_code == 200
    assert response.json() == {
        "id": str(user.id),
        "email": "me@example.test",
        "full_name": "Ada Lovelace",
    }


def test_me_without_token_is_401(client):
    assert client.get("/me").status_code == 401


# --- GET /businesses ---------------------------------------------------------


def test_list_shows_only_my_businesses_with_my_role(client, db_session, headers_for):
    me, other = make_user(db_session), make_user(db_session)
    mine = make_business(db_session, me, name="Mine")
    theirs = make_business(db_session, other, name="Theirs")
    add_member(db_session, theirs, me)
    make_business(db_session, other, name="Not mine")

    response = client.get("/businesses", headers=headers_for(me))
    assert response.status_code == 200
    listed = {(b["id"], b["name"], b["currency"], b["role"]) for b in response.json()}
    assert listed == {
        (str(mine.id), "Mine", "CAD", "owner"),
        (str(theirs.id), "Theirs", "CAD", "member"),
    }


def test_list_is_empty_for_a_user_with_no_businesses(client, db_session, headers_for):
    response = client.get("/businesses", headers=headers_for(make_user(db_session)))
    assert (response.status_code, response.json()) == (200, [])


# --- POST /businesses --------------------------------------------------------


def test_create_makes_the_caller_the_only_owner(client, db_session, headers_for):
    user = make_user(db_session)
    headers = headers_for(user)
    before = len(client.get("/businesses", headers=headers).json())

    response = client.post(
        "/businesses", json={"name": "  Acme Ltd  "}, headers=headers
    )
    assert response.status_code == 201
    body = response.json()
    # trimmed; no currency sent: CAD
    assert (body["name"], body["currency"], body["role"]) == (
        "Acme Ltd",
        "CAD",
        "owner",
    )

    memberships = db_session.scalars(
        select(BusinessMembership).where(
            BusinessMembership.business_id == uuid.UUID(body["id"])
        )
    ).all()
    assert [(m.user_id, m.role) for m in memberships] == [
        (user.id, MembershipRole.OWNER)
    ]
    assert len(client.get("/businesses", headers=headers).json()) == before + 1


@pytest.mark.parametrize(
    "body",
    [
        BAD_BODIES[k]
        for k in ("blank name", "201-character name", "extra field owner_id")
    ],
    ids=["blank name", "201-character name", "extra field owner_id"],
)
def test_create_rejects_bad_bodies(client, db_session, headers_for, body):
    user = make_user(db_session)
    response = client.post("/businesses", json=body, headers=headers_for(user))
    assert response.status_code == 422
    count = db_session.scalar(
        select(func.count())
        .select_from(BusinessMembership)
        .where(BusinessMembership.user_id == user.id)
    )
    assert count == 0


def test_create_with_a_currency(client, db_session, headers_for):
    user = make_user(db_session)
    response = client.post(
        "/businesses",
        json={"name": "Acme", "currency": "USD"},
        headers=headers_for(user),
    )
    assert response.status_code == 201
    assert response.json()["currency"] == "USD"
    got = client.get(f"/businesses/{response.json()['id']}", headers=headers_for(user))
    assert got.json()["currency"] == "USD"


@pytest.mark.parametrize("currency", ["usd", "US", "USDX", "", " USD", None])
def test_create_rejects_an_invalid_currency(client, db_session, headers_for, currency):
    user = make_user(db_session)
    response = client.post(
        "/businesses",
        json={"name": "Acme", "currency": currency},
        headers=headers_for(user),
    )
    assert response.status_code == 422


def test_create_without_token_is_401(client):
    assert client.post("/businesses", json={"name": "Acme"}).status_code == 401


# --- GET /businesses/{id} ----------------------------------------------------


def test_get_one_returns_id_name_role(client, db_session, headers_for):
    user = make_user(db_session)
    business = make_business(db_session, user, name="Acme")
    response = client.get(f"/businesses/{business.id}", headers=headers_for(user))
    assert response.status_code == 200
    assert response.json() == {
        "id": str(business.id),
        "name": "Acme",
        "currency": "CAD",
        "role": "owner",
    }


def test_get_one_unknown_or_someone_elses_is_404(client, db_session, headers_for):
    user, other = make_user(db_session), make_user(db_session)
    theirs = make_business(db_session, other)
    headers = headers_for(user)
    assert client.get(f"/businesses/{uuid.uuid4()}", headers=headers).status_code == 404
    assert client.get(f"/businesses/{theirs.id}", headers=headers).status_code == 404


# --- PATCH /businesses/{id} (N18) --------------------------------------------


def test_owner_renames_the_business(client, db_session, headers_for):
    owner = make_user(db_session)
    business = make_business(db_session, owner, name="Old")
    response = client.patch(
        f"/businesses/{business.id}",
        json={"name": "  New  "},
        headers=headers_for(owner),
    )
    assert response.status_code == 200
    assert response.json() == {
        "id": str(business.id),
        "name": "New",
        "currency": "CAD",
        "role": "owner",
    }
    db_session.refresh(business)
    assert (business.name, business.currency) == ("New", "CAD")


@pytest.mark.parametrize(
    ("body", "name", "currency"),
    [
        ({"currency": "USD"}, "Old", "USD"),
        ({"name": "New"}, "New", "EUR"),
        ({"name": "New", "currency": "GBP"}, "New", "GBP"),
    ],
    ids=["currency only", "name only", "both"],
)
def test_owner_changes_only_the_fields_sent(
    client, db_session, headers_for, body, name, currency
):
    owner = make_user(db_session)
    business = make_business(db_session, owner, name="Old", currency="EUR")
    response = client.patch(
        f"/businesses/{business.id}", json=body, headers=headers_for(owner)
    )
    assert response.status_code == 200
    assert (response.json()["name"], response.json()["currency"]) == (name, currency)
    db_session.refresh(business)
    assert (business.name, business.currency) == (name, currency)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"currency": "usd"},
        {"currency": "USDX"},
        {"currency": None},
        {"name": None},
        {"name": None, "currency": "USD"},
    ],
    ids=[
        "empty",
        "lowercase currency",
        "4-letter currency",
        "null currency",
        "null name",
        "null name with currency",
    ],
)
def test_update_rejects_empty_invalid_or_null(client, db_session, headers_for, body):
    owner = make_user(db_session)
    business = make_business(db_session, owner, name="Old")
    response = client.patch(
        f"/businesses/{business.id}", json=body, headers=headers_for(owner)
    )
    assert response.status_code == 422
    db_session.refresh(business)
    assert (business.name, business.currency) == ("Old", "CAD")


@pytest.mark.parametrize(
    "body",
    [
        BAD_BODIES[k]
        for k in (
            "blank name",
            "201-character name",
            "extra field role",
            "extra field id",
        )
    ],
    ids=["blank name", "201-character name", "extra field role", "extra field id"],
)
def test_rename_rejects_bad_bodies(client, db_session, headers_for, body):
    owner = make_user(db_session)
    business = make_business(db_session, owner, name="Old")
    response = client.patch(
        f"/businesses/{business.id}", json=body, headers=headers_for(owner)
    )
    assert response.status_code == 422
    db_session.refresh(business)
    assert business.name == "Old"


def test_member_cannot_rename(client, db_session, headers_for):
    owner, member = make_user(db_session), make_user(db_session)
    business = make_business(db_session, owner, name="Old")
    add_member(db_session, business, member)
    response = client.patch(
        f"/businesses/{business.id}", json={"name": "New"}, headers=headers_for(member)
    )
    assert response.status_code == 403
    db_session.refresh(business)
    assert business.name == "Old"


def test_rename_by_non_member_or_of_unknown_business_is_404(
    client, db_session, headers_for
):
    user, other = make_user(db_session), make_user(db_session)
    theirs = make_business(db_session, other, name="Old")
    headers = headers_for(user)
    for business_id in (theirs.id, uuid.uuid4()):
        response = client.patch(
            f"/businesses/{business_id}", json={"name": "New"}, headers=headers
        )
        assert response.status_code == 404
    db_session.refresh(theirs)
    assert theirs.name == "Old"


def test_rename_without_token_is_401(client, db_session):
    business = make_business(db_session, make_user(db_session))
    response = client.patch(f"/businesses/{business.id}", json={"name": "New"})
    assert response.status_code == 401
