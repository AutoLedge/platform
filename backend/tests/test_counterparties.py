"""normalize_name, get-or-create and GET /businesses/{id}/counterparties."""

import pytest
from sqlalchemy import func, select

from autoledge.models import Counterparty
from autoledge.services.counterparties import get_or_create, normalize_name
from tests.factories import add_member, make_business, make_user


@pytest.mark.parametrize(
    ("name", "normalized"),
    [
        ("Acme Supplies Ltd.", "acme supplies"),
        ("ACME  SUPPLIES, LTD", "acme supplies"),
        ("Acme Supplies", "acme supplies"),
        ("Café Étoile Inc.", "cafe etoile"),
        ("Smith & Sons Co.", "smith and sons"),
        ("Company Ltd", "company"),
        ("A.B.C. Corp", "a b c"),
        ("Acme Holdings Co. Ltd.", "acme holdings"),
        ("Boulangerie Ltée", "boulangerie"),
        ("Ltd", "ltd"),
        ("Inc. Magazine", "inc magazine"),  # only trailing legal forms go
        ("snake_case_name", "snake case name"),
        ("  Tab\tand\nnewline  ", "tab and newline"),
    ],
)
def test_normalize_name(name, normalized):
    assert normalize_name(name) == normalized


def test_get_or_create_reuses_and_keeps_the_first_spelling(db_session):
    business = make_business(db_session, make_user(db_session))
    first = get_or_create(db_session, business.id, "  Acme Supplies Ltd.  ")
    again = get_or_create(db_session, business.id, "ACME SUPPLIES, LTD")

    assert again.id == first.id
    assert (again.name, again.normalized_name) == (
        "Acme Supplies Ltd.",
        "acme supplies",
    )
    count = db_session.scalar(
        select(func.count()).where(Counterparty.business_id == business.id)
    )
    assert count == 1


def test_get_or_create_is_per_business(db_session):
    owner = make_user(db_session)
    one, two = make_business(db_session, owner), make_business(db_session, owner)
    assert (
        get_or_create(db_session, one.id, "Acme").id
        != get_or_create(db_session, two.id, "Acme").id
    )


# --- the endpoint ------------------------------------------------------------


@pytest.fixture
def owner(db_session):
    return make_user(db_session)


@pytest.fixture
def business(db_session, owner):
    business = make_business(db_session, owner)
    for name in ("Café Étoile Inc.", "Acme Supplies Ltd.", "Bakery 100% Natural"):
        get_or_create(db_session, business.id, name)
    return business


def names(client, business, headers, **params) -> list[str]:
    response = client.get(
        f"/businesses/{business.id}/counterparties", params=params, headers=headers
    )
    assert response.status_code == 200
    return [item["name"] for item in response.json()]


def test_lists_by_name(client, business, owner, headers_for):
    assert names(client, business, headers_for(owner)) == [
        "Acme Supplies Ltd.",
        "Bakery 100% Natural",
        "Café Étoile Inc.",
    ]


@pytest.mark.parametrize(
    ("q", "found"),
    [
        ("etoile", ["Café Étoile Inc."]),
        ("ÉTOILE", ["Café Étoile Inc."]),
        ("cafe et", ["Café Étoile Inc."]),
        ("supplies, ltd", ["Acme Supplies Ltd."]),
        ("100", ["Bakery 100% Natural"]),
        ("%", []),  # only punctuation: nothing to search for, not a wildcard
        ("zzz", []),
    ],
)
def test_search(client, business, owner, headers_for, q, found):
    assert names(client, business, headers_for(owner), q=q) == found


def test_limit(client, business, owner, headers_for):
    assert len(names(client, business, headers_for(owner), limit=2)) == 2


def test_another_business_counterparties_never_appear(
    client, db_session, business, owner, headers_for
):
    other = make_business(db_session, make_user(db_session))
    get_or_create(db_session, other.id, "Acme Other Corp")
    assert "Acme Other Corp" not in names(
        client, business, headers_for(owner), q="acme"
    )


def test_a_member_may_list(client, db_session, business, headers_for):
    member = make_user(db_session)
    add_member(db_session, business, member)
    assert len(names(client, business, headers_for(member))) == 3


def test_access(client, db_session, business, headers_for):
    url = f"/businesses/{business.id}/counterparties"
    assert client.get(url).status_code == 401
    stranger = make_user(db_session)
    assert client.get(url, headers=headers_for(stranger)).status_code == 404


@pytest.mark.parametrize("params", [{"q": ""}, {"q": "x" * 101}, {"limit": 51}])
def test_bad_parameters(client, business, owner, headers_for, params):
    response = client.get(
        f"/businesses/{business.id}/counterparties",
        params=params,
        headers=headers_for(owner),
    )
    assert response.status_code == 422
