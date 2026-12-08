"""normalize_name, get-or-create and GET /businesses/{id}/counterparties."""

import uuid

import pytest
from sqlalchemy import event, func, select

from autoledge.models import Counterparty, InvoiceDirection
from autoledge.services.counterparties import get_or_create, normalize_name
from tests.factories import add_member, make_business, make_invoice, make_user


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


@pytest.mark.parametrize(
    "params", [{"q": ""}, {"q": "x" * 101}, {"limit": 51}, {"direction": "both"}]
)
def test_bad_parameters(client, business, owner, headers_for, params):
    response = client.get(
        f"/businesses/{business.id}/counterparties",
        params=params,
        headers=headers_for(owner),
    )
    assert response.status_code == 422


# --- invoice counts and the detail endpoint (N26) -----------------------------


@pytest.fixture
def acme(db_session, business):
    """Acme with two payables and one receivable; the other two have none."""
    acme = get_or_create(db_session, business.id, "Acme Supplies Ltd.")
    for number, direction in (
        ("P-1", InvoiceDirection.PAYABLE),
        ("P-2", InvoiceDirection.PAYABLE),
        ("R-1", InvoiceDirection.RECEIVABLE),
    ):
        make_invoice(db_session, business, acme, number=number, direction=direction)
    return acme


def counts(client, business, headers, **params) -> dict[str, int]:
    response = client.get(
        f"/businesses/{business.id}/counterparties", params=params, headers=headers
    )
    assert response.status_code == 200
    return {item["name"]: item["invoice_count"] for item in response.json()}


@pytest.mark.parametrize(
    ("params", "acme_count"),
    [({}, 3), ({"direction": "payable"}, 2), ({"direction": "receivable"}, 1)],
    ids=["total", "payable", "receivable"],
)
def test_list_counts_invoices(
    client, business, owner, acme, headers_for, params, acme_count
):
    assert counts(client, business, headers_for(owner), **params) == {
        "Acme Supplies Ltd.": acme_count,
        "Bakery 100% Natural": 0,
        "Café Étoile Inc.": 0,
    }


def test_list_counts_in_the_same_statement(
    client, db_session, business, owner, acme, headers_for
):
    """However many counterparties, one statement reads them with their counts."""
    statements: list[str] = []

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    connection = db_session.connection()
    event.listen(connection, "before_cursor_execute", record)
    try:
        counts(client, business, headers_for(owner))
    finally:
        event.remove(connection, "before_cursor_execute", record)
    reading_invoices = [s for s in statements if "FROM invoices" in s]
    assert len(reading_invoices) == 1
    assert "FROM counterparties" in reading_invoices[0]


def detail(client, business, counterparty_id, headers, **params):
    return client.get(
        f"/businesses/{business.id}/counterparties/{counterparty_id}",
        params=params,
        headers=headers,
    )


@pytest.mark.parametrize(
    ("params", "acme_count"),
    [({}, 3), ({"direction": "payable"}, 2)],
    ids=["total", "payable"],
)
def test_detail(client, business, owner, acme, headers_for, params, acme_count):
    response = detail(client, business, acme.id, headers_for(owner), **params)
    assert response.status_code == 200
    assert response.json() == {
        "id": str(acme.id),
        "name": "Acme Supplies Ltd.",
        "invoice_count": acme_count,
    }


def test_detail_of_another_business_or_unknown_id_is_404(
    client, db_session, business, owner, headers_for
):
    other = make_business(db_session, make_user(db_session))
    theirs = get_or_create(db_session, other.id, "Acme Other Corp")
    for counterparty_id in (theirs.id, uuid.uuid4()):
        response = detail(client, business, counterparty_id, headers_for(owner))
        assert response.status_code == 404


def test_detail_access(client, db_session, business, acme, headers_for):
    member = make_user(db_session)
    add_member(db_session, business, member)
    assert detail(client, business, acme.id, headers_for(member)).status_code == 200
    stranger = make_user(db_session)
    assert detail(client, business, acme.id, headers_for(stranger)).status_code == 404
    assert detail(client, business, acme.id, {}).status_code == 401


def test_detail_bad_direction_is_422(client, business, owner, acme, headers_for):
    response = detail(client, business, acme.id, headers_for(owner), direction="x")
    assert response.status_code == 422
