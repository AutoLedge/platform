"""GET /businesses/{id}/transactions: the existing list (first tests of it)
and the reconciliation fields and filter added in N21.6."""

import datetime as dt
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import event, select

from autoledge.models import Invoice, InvoiceDirection, MatchStatus
from tests.factories import (
    add_member,
    make_business,
    make_counterparty,
    make_financial_account,
    make_invoice,
    make_match,
    make_transaction,
    make_user,
)

MARKED_AT = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


@pytest.fixture
def owner(db_session):
    return make_user(db_session)


@pytest.fixture
def business(db_session, owner):
    return make_business(db_session, owner)


@pytest.fixture
def auth(owner, headers_for):
    return headers_for(owner)


@pytest.fixture
def url(business):
    return f"/businesses/{business.id}/transactions"


@pytest.fixture
def accounts(db_session, business):
    return (
        make_financial_account(db_session, business, name="Chequing", mask="1111"),
        make_financial_account(db_session, business, name="Visa", mask="2222"),
    )


def invoice(db_session, business, number, total="100.00"):
    return make_invoice(
        db_session,
        business,
        make_counterparty(db_session, business, f"Vendor {number}"),
        number=number,
        direction=InvoiceDirection.PAYABLE,
        currency="CAD",
        total=Decimal(total),
    )


@pytest.fixture
def dataset(db_session, business, owner, accounts):
    """One live transaction per reconciliation status, plus rows that must
    never be listed. Named by description."""
    chequing, visa = accounts

    def txn(description, date, account=chequing, **kw):
        return make_transaction(
            db_session,
            account,
            description=description,
            merchant_name=kw.pop("merchant_name", None),
            date=dt.date(2026, 11, date),
            **kw,
        )

    t = {
        "unmatched": txn("Coffee 50% off", 1, merchant_name="Cafe"),
        "partial": txn("Hardware store", 2),
        "matched": txn("Two invoices", 3, account=visa),
        "no_invoice_needed": txn(
            "Bank fee", 3, no_invoice_marked_at=MARKED_AT, no_invoice_marked_by=owner.id
        ),
        "pending": txn("Pending charge", 4, account=visa, pending=True),
    }
    make_match(
        db_session,
        invoice(db_session, business, "P1"),
        t["partial"],
        amount=Decimal("40.00"),
    )
    first = make_match(
        db_session,
        invoice(db_session, business, "P2"),
        t["matched"],
        amount=Decimal("60.00"),
    )
    second = make_match(
        db_session,
        invoice(db_session, business, "P3"),
        t["matched"],
        amount=Decimal("40.00"),
    )
    first.decided_at = dt.datetime(2026, 11, 10, tzinfo=dt.UTC)
    second.decided_at = dt.datetime(2026, 11, 11, tzinfo=dt.UTC)
    # A rejection allocates nothing and never shows in `invoices`.
    make_match(
        db_session,
        invoice(db_session, business, "P4"),
        t["unmatched"],
        status=MatchStatus.REJECTED,
    )

    txn("Removed", 5, removed_at=MARKED_AT)
    other_owner = make_user(db_session)
    other = make_business(db_session, other_owner)
    make_transaction(
        db_session, make_financial_account(db_session, other), description="Other"
    )
    db_session.flush()
    return t


def descriptions(response):
    assert response.status_code == 200, response.text
    return [item["description"] for item in response.json()["items"]]


def test_lists_live_rows_newest_first_with_their_fields(client, url, auth, dataset):
    data = client.get(url, headers=auth).json()
    # Date, then id, descending ("Two invoices" and "Bank fee" share a date).
    newest_first = sorted(dataset.values(), key=lambda t: (t.date, str(t.id)))[::-1]
    assert [i["id"] for i in data["items"]] == [str(t.id) for t in newest_first]
    assert data["next_cursor"] is None
    item = next(i for i in data["items"] if i["description"] == "Two invoices")
    assert item["account_name"] == "Visa"
    assert item["account_mask"] == "2222"
    assert Decimal(item["amount"]) == Decimal("100.00")
    assert item["currency"] == "CAD"
    assert item["date"] == "2026-11-03"
    assert "plaid_transaction_id" not in item


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        (
            {"from": "2026-11-02", "to": "2026-11-03"},
            {"Hardware store", "Two invoices", "Bank fee"},
        ),
        ({"from": "2026-11-04"}, {"Pending charge"}),
        ({"to": "2026-11-01"}, {"Coffee 50% off"}),
        ({"pending": "true"}, {"Pending charge"}),
        ({"q": "CAFE"}, {"Coffee 50% off"}),  # merchant name, any case
        ({"q": "50%"}, {"Coffee 50% off"}),  # % is literal
        ({"q": "5%"}, set()),
        ({"q": "bank", "pending": "false", "to": "2026-11-03"}, {"Bank fee"}),
    ],
)
def test_filters(client, url, auth, dataset, params, expected):
    assert set(descriptions(client.get(url, headers=auth, params=params))) == expected


def test_account_filter(client, url, auth, dataset, accounts):
    params = {"account_id": str(accounts[1].id)}
    assert set(descriptions(client.get(url, headers=auth, params=params))) == {
        "Two invoices",
        "Pending charge",
    }


def test_invalid_parameters(client, url, auth):
    response = client.get(
        url, headers=auth, params={"from": "2026-11-02", "to": "2026-11-01"}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "'from' must be on or before 'to'"
    for params in ({"limit": 0}, {"limit": 201}, {"reconciliation": "open"}):
        assert client.get(url, headers=auth, params=params).status_code == 422
    response = client.get(url, headers=auth, params={"cursor": "not-a-cursor"})
    assert response.status_code == 400


def test_pages_join_up(client, url, auth, dataset):
    everything = descriptions(client.get(url, headers=auth))
    seen, cursor = [], None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        data = client.get(url, headers=auth, params=params).json()
        seen += [i["description"] for i in data["items"]]
        cursor = data["next_cursor"]
        if cursor is None:
            break
    assert seen == everything


def test_access(client, db_session, url, headers_for, business):
    assert client.get(url).status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    assert client.get(url, headers=headers_for(stranger)).status_code == 404
    member = make_user(db_session)
    add_member(db_session, business, member)
    assert client.get(url, headers=headers_for(member)).status_code == 200


# --- reconciliation fields and filter ------------------------------------------


@pytest.mark.parametrize(
    ("key", "status", "matched", "invoices"),
    [
        ("unmatched", "unmatched", "0", []),  # its rejection isn't listed
        ("partial", "partial", "40.00", ["P1"]),
        ("matched", "matched", "100.00", ["P2", "P3"]),  # oldest match first
        ("no_invoice_needed", "no_invoice_needed", "0", []),
        ("pending", None, "0", []),
    ],
)
def test_reconciliation_fields(
    client, url, auth, dataset, key, status, matched, invoices
):
    items = client.get(url, headers=auth).json()["items"]
    item = next(i for i in items if i["id"] == str(dataset[key].id))
    assert item["reconciliation_status"] == status
    assert Decimal(item["matched_amount"]) == Decimal(matched)
    assert [i["invoice_number"] for i in item["invoices"]] == invoices
    assert (item["no_invoice_marked_at"] is not None) == (key == "no_invoice_needed")


def test_invoice_entries(client, url, auth, dataset):
    items = client.get(url, headers=auth).json()["items"]
    item = next(i for i in items if i["id"] == str(dataset["matched"].id))
    first = item["invoices"][0]
    assert first["counterparty_name"] == "Vendor P2"
    assert Decimal(first["amount"]) == Decimal("60.00")
    assert set(first) == {
        "match_id",
        "invoice_id",
        "invoice_number",
        "counterparty_name",
        "amount",
    }


@pytest.mark.parametrize(
    "value", ["unmatched", "partial", "matched", "no_invoice_needed", "pending"]
)
def test_reconciliation_filter(client, url, auth, dataset, value):
    response = client.get(url, headers=auth, params={"reconciliation": value})
    assert [i["id"] for i in response.json()["items"]] == [str(dataset[value].id)]


def test_reconciliation_filter_combines_with_others_and_the_cursor(
    client, db_session, url, auth, dataset, accounts
):
    for day in (6, 7):
        make_transaction(
            db_session,
            accounts[0],
            description=f"More {day}",
            date=dt.date(2026, 11, day),
        )
    params = {
        "reconciliation": "unmatched",
        "account_id": str(accounts[0].id),
        "limit": 2,
    }
    first = client.get(url, headers=auth, params=params).json()
    second = client.get(
        url, headers=auth, params=params | {"cursor": first["next_cursor"]}
    ).json()
    assert [i["description"] for i in first["items"] + second["items"]] == [
        "More 7",
        "More 6",
        "Coffee 50% off",
    ]
    assert second["next_cursor"] is None


def test_no_invoice_endpoint_returns_the_full_response(client, url, auth, dataset):
    txn = dataset["unmatched"]
    response = client.post(f"{url}/{txn.id}/no-invoice", headers=auth)
    assert response.status_code == 200
    data = response.json()
    assert data["reconciliation_status"] == "no_invoice_needed"
    assert data["no_invoice_marked_at"] is not None
    listed = next(
        i
        for i in client.get(url, headers=auth).json()["items"]
        if i["id"] == str(txn.id)
    )
    assert listed == data


def test_a_constant_number_of_queries(client, db_session, url, auth, dataset, business):
    """A page costs the same queries with 1 row or many (auth included)."""

    def count(params):
        statements = []

        def record(*args):
            statements.append(args)

        connection = db_session.connection()
        event.listen(connection, "before_cursor_execute", record)
        try:
            assert client.get(url, headers=auth, params=params).status_code == 200
        finally:
            event.remove(connection, "before_cursor_execute", record)
        return len(statements)

    assert count({"reconciliation": "partial"}) == count({})


# --- invoice_id filter (N26) --------------------------------------------------


@pytest.fixture
def split(db_session, business, accounts, dataset):
    """An invoice paid by three transactions over both accounts, plus a
    rejected one and one it would only be suggested for (nothing stored)."""
    chequing, visa = accounts
    paid = invoice(db_session, business, "SPLIT", total="300.00")

    def txn(description, day, account, **kw):
        return make_transaction(
            db_session,
            account,
            description=description,
            date=dt.date(2026, 11, day),
            **kw,
        )

    for description, day, account in (
        ("Split part A", 8, chequing),
        ("Split part B", 9, visa),
        ("Split part C", 10, chequing),
    ):
        # Each 100.00 transaction pays 100.00 of it: each one is matched.
        make_match(
            db_session, paid, txn(description, day, account), amount=Decimal("100.00")
        )
    make_match(
        db_session,
        paid,
        txn("Split rejected", 11, chequing),
        status=MatchStatus.REJECTED,
    )
    txn("Split suggestion only", 12, chequing, amount=Decimal("300.00"))
    db_session.flush()
    return paid


def by_invoice(client, url, auth, invoice_id, **params):
    return descriptions(
        client.get(url, headers=auth, params={"invoice_id": str(invoice_id)} | params)
    )


def test_invoice_filter_keeps_its_confirmed_transactions_newest_first(
    client, url, auth, split
):
    assert by_invoice(client, url, auth, split.id) == [
        "Split part C",
        "Split part B",
        "Split part A",
    ]


def test_invoice_filter_with_one_confirmed_match(
    client, db_session, url, auth, dataset
):
    p1 = db_session.scalars(select(Invoice).where(Invoice.invoice_number == "P1")).one()
    assert by_invoice(client, url, auth, p1.id) == ["Hardware store"]
    # P4 only has a rejected decision.
    p4 = db_session.scalars(select(Invoice).where(Invoice.invoice_number == "P4")).one()
    assert by_invoice(client, url, auth, p4.id) == []


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"q": "part b"}, ["Split part B"]),
        ({"from": "2026-11-09", "to": "2026-11-09"}, ["Split part B"]),
        ({"pending": "true"}, []),
        (
            {"reconciliation": "matched"},
            ["Split part C", "Split part B", "Split part A"],
        ),
        ({"reconciliation": "partial"}, []),
    ],
)
def test_invoice_filter_combines_with_the_others(
    client, url, auth, split, params, expected
):
    assert by_invoice(client, url, auth, split.id, **params) == expected


def test_invoice_filter_combines_with_the_account(client, url, auth, split, accounts):
    params = {"account_id": str(accounts[0].id)}
    assert by_invoice(client, url, auth, split.id, **params) == [
        "Split part C",
        "Split part A",
    ]


def test_invoice_filter_pages(client, url, auth, split):
    params = {"invoice_id": str(split.id), "limit": 2}
    first = client.get(url, headers=auth, params=params).json()
    second = client.get(
        url, headers=auth, params=params | {"cursor": first["next_cursor"]}
    ).json()
    assert [i["description"] for i in first["items"] + second["items"]] == [
        "Split part C",
        "Split part B",
        "Split part A",
    ]
    assert second["next_cursor"] is None


def test_invoice_filter_of_another_business_or_unknown_invoice_is_empty(
    client, db_session, url, auth, dataset
):
    other = make_business(db_session, make_user(db_session))
    account = make_financial_account(db_session, other)
    theirs = invoice(db_session, other, "THEIRS")
    make_match(db_session, theirs, make_transaction(db_session, account))
    for invoice_id in (theirs.id, uuid.uuid4()):
        response = client.get(url, headers=auth, params={"invoice_id": str(invoice_id)})
        assert response.status_code == 200
        assert response.json() == {"items": [], "next_cursor": None}


def test_invoice_filter_bad_id_is_422(client, url, auth):
    response = client.get(url, headers=auth, params={"invoice_id": "not-a-uuid"})
    assert response.status_code == 422


# --- counts per status tab ----------------------------------------------------

TABS = ["unmatched", "partial", "matched", "no_invoice_needed", "pending"]


def tab_counts(client, url, auth, **params):
    response = client.get(f"{url}/counts", headers=auth, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def statements(client, db_session, target, auth, params) -> int:
    """SQL statements one request runs, auth included."""
    seen = []

    def record(*args):
        seen.append(args)

    connection = db_session.connection()
    event.listen(connection, "before_cursor_execute", record)
    try:
        assert client.get(target, headers=auth, params=params).status_code == 200
    finally:
        event.remove(connection, "before_cursor_execute", record)
    return len(seen)


def test_counts_without_filters_match_the_summary(client, url, auth, business, dataset):
    # One live row per tab; the removed one and the other business's aren't counted.
    counts = tab_counts(client, url, auth)
    assert counts == {"total": 5} | dict.fromkeys(TABS, 1)
    summary = client.get(
        f"/businesses/{business.id}/reconciliation/summary", headers=auth
    ).json()["transactions"]
    assert summary == {tab: counts[tab] for tab in TABS}


@pytest.mark.parametrize(
    "filters",
    [
        "none",
        "dates",
        "search",
        "account",
        "search and dates",
        "invoice",
        "account and invoice",
    ],
)
def test_each_tab_count_is_its_list_length(client, url, auth, accounts, split, filters):
    chequing, visa = (str(a.id) for a in accounts)
    params = {
        "none": {},
        "dates": {"from": "2026-11-02", "to": "2026-11-09"},
        "search": {"q": "split"},
        "account": {"account_id": visa},
        "search and dates": {"q": "s", "from": "2026-11-03", "to": "2026-11-10"},
        "invoice": {"invoice_id": str(split.id)},
        "account and invoice": {"account_id": chequing, "invoice_id": str(split.id)},
    }[filters]
    counts = tab_counts(client, url, auth, **params)

    def listed(**extra):
        response = client.get(url, headers=auth, params=params | {"limit": 200} | extra)
        return len(descriptions(response))

    for tab in TABS:
        assert counts[tab] == listed(reconciliation=tab), tab
    assert counts["total"] == listed() == sum(counts[tab] for tab in TABS)


def test_counts_for_another_business_or_unknown_invoice_are_zeros(
    client, db_session, url, auth, dataset
):
    other = make_business(db_session, make_user(db_session))
    theirs = invoice(db_session, other, "THEIRS")
    make_match(
        db_session,
        theirs,
        make_transaction(db_session, make_financial_account(db_session, other)),
    )
    for invoice_id in (theirs.id, uuid.uuid4()):
        counts = tab_counts(client, url, auth, invoice_id=str(invoice_id))
        assert counts == {"total": 0} | dict.fromkeys(TABS, 0)


def test_counts_invalid_parameters(client, url, auth):
    response = client.get(
        f"{url}/counts", headers=auth, params={"from": "2026-11-02", "to": "2026-11-01"}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "'from' must be on or before 'to'"
    for params in ({"account_id": "x"}, {"invoice_id": "x"}, {"q": ""}):
        assert (
            client.get(f"{url}/counts", headers=auth, params=params).status_code == 422
        )


def test_counts_run_one_query(client, db_session, url, auth, accounts, split):
    every_filter = {
        "from": "2026-11-01",
        "to": "2026-11-30",
        "account_id": str(accounts[0].id),
        "q": "split",
        "invoice_id": str(split.id),
    }
    # A list page with no rows runs auth plus one query.
    one_query = statements(client, db_session, url, auth, {"q": "nothing like it"})
    for params in ({}, every_filter):
        assert (
            statements(client, db_session, f"{url}/counts", auth, params) == one_query
        )


def test_counts_access(client, db_session, url, headers_for, business):
    assert client.get(f"{url}/counts").status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    assert client.get(f"{url}/counts", headers=headers_for(stranger)).status_code == 404
    member = make_user(db_session)
    add_member(db_session, business, member)
    assert client.get(f"{url}/counts", headers=headers_for(member)).status_code == 200
