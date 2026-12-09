"""The invoices API: create, list, read, edit, delete (any member)."""

import datetime as dt
import logging
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select

from autoledge.api.routes import invoices as invoice_routes
from autoledge.models import (
    Counterparty,
    Invoice,
    InvoiceDirection,
    InvoiceFile,
    MatchStatus,
)
from tests.factories import (
    add_member,
    make_business,
    make_counterparty,
    make_financial_account,
    make_invoice,
    make_invoice_file,
    make_match,
    make_transaction,
    make_user,
)

DUPLICATE_MESSAGE = (
    "An invoice with this number already exists for this counterparty and direction"
)

FUTURE, PAST = "2099-12-31", dt.date(2026, 1, 31)


def body(**changes) -> dict:
    """A valid create body; pass a field as None to leave it out."""
    data = {
        "counterparty_name": "Acme Supplies Ltd.",
        "direction": "payable",
        "invoice_number": "INV-1",
        "issue_date": "2026-11-15",
        "due_date": FUTURE,
        "currency": "CAD",
        "total": "100.00",
    } | changes
    return {name: value for name, value in data.items() if value is not None}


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
    return f"/businesses/{business.id}/invoices"


@pytest.fixture
def invoice(db_session, business):
    return make_invoice(db_session, business, make_counterparty(db_session, business))


def matched_invoice(db_session, business, amount: str, name="Matched Co"):
    """An invoice of 100.00 with `amount` already matched (set directly)."""
    counterparty = make_counterparty(db_session, business, name)
    return make_invoice(
        db_session, business, counterparty, amount_matched=Decimal(amount)
    )


def count(db_session, model) -> int:
    return db_session.scalar(select(func.count()).select_from(model))


# --- access, for every endpoint ----------------------------------------------

ENDPOINTS = [
    ("post", "", body()),
    ("get", "", None),
    ("get", "/counts", None),
    ("get", "/{id}", None),
    ("patch", "/{id}", {"notes": "x"}),
    ("delete", "/{id}", None),
]


@pytest.mark.parametrize(("method", "suffix", "json"), ENDPOINTS)
def test_access(
    client, db_session, business, url, invoice, headers_for, method, suffix, json
):
    target = url + suffix.format(id=invoice.id)
    send = getattr(client, method)
    kwargs = {"json": json} if json else {}

    assert send(target, **kwargs).status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    assert send(target, headers=headers_for(stranger), **kwargs).status_code == 404
    member = make_user(db_session)
    add_member(db_session, business, member)
    assert send(target, headers=headers_for(member), **kwargs).status_code < 300


@pytest.mark.parametrize(
    ("method", "json"), [("get", None), ("patch", {"notes": "x"}), ("delete", None)]
)
def test_another_business_invoice_or_an_unknown_id_is_404(
    client, db_session, owner, url, auth, method, json
):
    theirs = make_business(db_session, make_user(db_session))
    their_invoice = make_invoice(
        db_session, theirs, make_counterparty(db_session, theirs)
    )
    kwargs = {"json": json} if json else {}
    for invoice_id in (their_invoice.id, uuid.uuid4()):
        response = getattr(client, method)(
            f"{url}/{invoice_id}", headers=auth, **kwargs
        )
        assert response.status_code == 404
    assert db_session.get(Invoice, their_invoice.id) is not None


# --- create ------------------------------------------------------------------


def test_create(client, db_session, owner, url, auth):
    response = client.post(url, json=body(notes="  Net 30  "), headers=auth)
    assert response.status_code == 201
    data = response.json()
    expected = {
        "counterparty_name": "Acme Supplies Ltd.",
        "direction": "payable",
        "invoice_number": "INV-1",
        "issue_date": "2026-11-15",
        "due_date": FUTURE,
        "currency": "CAD",
        "reconciliation_status": "unmatched",
        "overdue": False,
        "notes": "Net 30",
        "has_file": False,
        "file": None,
        "created_by_name": "Test User",  # the owner's profile
        "matched_transaction_count": 0,
    }
    assert {name: data[name] for name in expected} == expected
    amounts = [Decimal(data[k]) for k in ("total", "amount_matched", "remaining")]
    assert amounts == [100, 0, 100]
    assert db_session.get(Invoice, uuid.UUID(data["id"])).created_by == owner.id


def test_the_counterparty_is_reused_by_another_spelling(client, db_session, url, auth):
    first = client.post(url, json=body(), headers=auth).json()
    second = client.post(
        url,
        json=body(counterparty_name="ACME Supplies, Ltd.", invoice_number="INV-2"),
        headers=auth,
    ).json()
    assert second["counterparty_id"] == first["counterparty_id"]
    assert second["counterparty_name"] == "Acme Supplies Ltd."  # first spelling
    assert count(db_session, Counterparty) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {},  # the exact same invoice
        {"counterparty_name": "ACME SUPPLIES"},  # same counterparty, other spelling
        {"invoice_number": "  INV-1 "},  # trimmed
    ],
)
def test_a_duplicate_is_409(client, url, auth, changes):
    first = client.post(url, json=body(), headers=auth)
    assert first.status_code == 201
    response = client.post(url, json=body(**changes), headers=auth)
    assert response.status_code == 409
    assert response.json() == {
        "detail": {
            "code": "duplicate_invoice_number",
            "message": DUPLICATE_MESSAGE,
            "invoice_id": first.json()["id"],
        }
    }


def test_a_duplicate_whose_invoice_is_gone_is_the_plain_409(
    client, url, auth, monkeypatch
):
    """The existing invoice deleted between the failed flush and the lookup."""
    assert client.post(url, json=body(), headers=auth).status_code == 201
    monkeypatch.setattr(invoice_routes, "_existing_duplicate", lambda *args: None)
    response = client.post(url, json=body(), headers=auth)
    assert response.status_code == 409
    assert response.json() == {"detail": DUPLICATE_MESSAGE}


@pytest.mark.parametrize(
    "changes", [{"direction": "receivable"}, {"counterparty_name": "Other Co"}]
)
def test_the_same_number_is_fine_elsewhere(client, url, auth, changes):
    assert client.post(url, json=body(), headers=auth).status_code == 201
    assert client.post(url, json=body(**changes), headers=auth).status_code == 201


@pytest.mark.parametrize(
    "changes",
    [
        {"currency": "CA"},
        {"currency": "C4D"},
        {"total": "0"},
        {"total": "-1.00"},
        {"total": "10.123"},
        {"total": "1234567890123456"},
        {"due_date": "2026-11-14"},
        {"invoice_number": "   "},
        {"counterparty_name": "   "},
        {"counterparty_name": "---"},
        {"direction": "both"},
        {"notes": "x" * 2001},
        {"total": None},
        {"created_by": str(uuid.uuid4())},  # extra field
        {"business_id": str(uuid.uuid4())},  # extra field
    ],
)
def test_invalid_create_is_422(client, db_session, url, auth, changes):
    assert client.post(url, json=body(**changes), headers=auth).status_code == 422
    assert count(db_session, Invoice) == 0


def test_currency_is_upper_cased(client, url, auth):
    response = client.post(url, json=body(currency=" usd "), headers=auth)
    assert response.json()["currency"] == "USD"


# --- list --------------------------------------------------------------------


@pytest.fixture
def seeded(db_session, business):
    """Four invoices, newest first: A, B, C, D."""
    acme = make_counterparty(db_session, business, "Acme")
    bakery = make_counterparty(db_session, business, "Bake 50% Off")
    rows = [
        # number, counterparty, direction, issue, due, matched (of 100)
        ("INV-100", acme, "payable", dt.date(2026, 3, 1), dt.date(2099, 1, 1), 0),
        ("INV-200", acme, "receivable", dt.date(2026, 2, 1), None, 40),
        ("B-7", bakery, "payable", dt.date(2026, 1, 1), PAST, 0),
        ("B_8", bakery, "receivable", dt.date(2025, 12, 1), dt.date(2025, 12, 31), 100),
    ]
    for number, counterparty, direction, issue, due, matched in rows:
        make_invoice(
            db_session,
            business,
            counterparty,
            number=number,
            direction=InvoiceDirection(direction),
            issue_date=issue,
            due_date=due,
            amount_matched=Decimal(matched),
        )
    return {"acme": acme, "bakery": bakery}


def numbers(client, url, auth, **params) -> list[str]:
    response = client.get(url, params=params, headers=auth)
    assert response.status_code == 200, response.json()
    return [item["invoice_number"] for item in response.json()["items"]]


def test_list_is_newest_first(client, url, auth, seeded):
    assert numbers(client, url, auth) == ["INV-100", "INV-200", "B-7", "B_8"]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"status": "unmatched"}, ["INV-100", "B-7"]),
        ({"status": "partial"}, ["INV-200"]),
        ({"status": "matched"}, ["B_8"]),
        ({"direction": "receivable"}, ["INV-200", "B_8"]),
        ({"q": "inv-1"}, ["INV-100"]),  # the number, any case
        ({"q": "bake"}, ["B-7", "B_8"]),  # the counterparty name
        ({"q": "%"}, ["B-7", "B_8"]),  # literal: only "Bake 50% Off" has one
        ({"q": "_"}, ["B_8"]),  # literal: only "B_8" has one
        ({"from": "2026-01-01", "to": "2026-02-01"}, ["INV-200", "B-7"]),
        ({"from": "2026-02-02"}, ["INV-100"]),
        ({"to": "2025-12-01"}, ["B_8"]),
        ({"overdue": "true"}, ["B-7"]),  # matched B_8 is past due but not overdue
        ({"overdue": "false"}, ["INV-100", "INV-200", "B_8"]),
        ({"direction": "payable", "overdue": "false"}, ["INV-100"]),
        ({"status": "unmatched", "q": "b", "from": "2026-01-01"}, ["B-7"]),
    ],
)
def test_list_filters(client, url, auth, seeded, params, expected):
    assert numbers(client, url, auth, **params) == expected


def test_list_by_counterparty(client, url, auth, seeded):
    bakery = str(seeded["bakery"].id)
    assert numbers(client, url, auth, counterparty_id=bakery) == ["B-7", "B_8"]


def test_list_fields(client, url, auth, seeded):
    items = client.get(url, params={"q": "B-7"}, headers=auth).json()["items"]
    (item,) = items
    assert item["counterparty_name"] == "Bake 50% Off"
    assert item["overdue"] is True and item["has_file"] is False
    # Detail only: never in the list.
    for name in ("file", "created_by_name", "matched_transaction_count"):
        assert name not in item


# --- counts per status tab ----------------------------------------------------

STATUSES = ["unmatched", "partial", "matched"]


def tab_counts(client, url, auth, **params) -> dict:
    response = client.get(f"{url}/counts", params=params, headers=auth)
    assert response.status_code == 200, response.json()
    return response.json()


def test_counts_without_filters_match_the_summary(
    client, db_session, business, url, auth, seeded
):
    theirs = make_business(db_session, make_user(db_session))
    make_invoice(db_session, theirs, make_counterparty(db_session, theirs))
    counts = tab_counts(client, url, auth)
    assert counts == {"total": 4, "unmatched": 2, "partial": 1, "matched": 1}
    summary = client.get(
        f"/businesses/{business.id}/reconciliation/summary", headers=auth
    ).json()["invoices"]
    assert {name: summary[name] for name in counts} == counts


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"direction": "receivable"},
        {"counterparty": "bakery"},
        {"q": "inv"},
        {"from": "2026-01-01", "to": "2026-02-01"},
        {"overdue": "true"},
        {"overdue": "false"},
        {"q": "b", "from": "2026-01-01"},
        {"direction": "payable", "counterparty": "acme"},
    ],
)
def test_each_tab_count_is_its_list_length(client, url, auth, seeded, params):
    params = dict(params)
    if "counterparty" in params:
        params["counterparty_id"] = str(seeded[params.pop("counterparty")].id)
    counts = tab_counts(client, url, auth, **params)
    for name in STATUSES:
        assert counts[name] == len(numbers(client, url, auth, status=name, **params))
    assert counts["total"] == len(numbers(client, url, auth, **params))
    assert counts["total"] == sum(counts[name] for name in STATUSES)


def test_counts_invalid_parameters(client, url, auth):
    response = client.get(
        f"{url}/counts", params={"from": "2026-02-02", "to": "2026-02-01"}, headers=auth
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "'from' must be on or before 'to'"
    for params in ({"direction": "sideways"}, {"counterparty_id": "x"}):
        assert (
            client.get(f"{url}/counts", params=params, headers=auth).status_code == 422
        )


def test_counts_run_one_query(client, db_session, url, auth, seeded):
    def statements(target, params):
        seen = []

        def record(*args):
            seen.append(args)

        connection = db_session.connection()
        event.listen(connection, "before_cursor_execute", record)
        try:
            assert client.get(target, params=params, headers=auth).status_code == 200
        finally:
            event.remove(connection, "before_cursor_execute", record)
        return len(seen)

    every_filter = {
        "direction": "payable",
        "counterparty_id": str(seeded["acme"].id),
        "q": "inv",
        "from": "2026-01-01",
        "to": "2026-12-31",
        "overdue": "false",
    }
    # A list page is auth plus one query.
    one_query = statements(url, {})
    for params in ({}, every_filter):
        assert statements(f"{url}/counts", params) == one_query


def test_list_shows_has_file(client, db_session, url, auth, invoice):
    make_invoice_file(db_session, invoice)
    (item,) = client.get(url, headers=auth).json()["items"]
    assert item["has_file"] is True


def test_list_never_shows_another_business(client, db_session, url, auth, seeded):
    theirs = make_business(db_session, make_user(db_session))
    make_invoice(db_session, theirs, make_counterparty(db_session, theirs, "Acme"))
    assert numbers(client, url, auth, q="INV") == ["INV-100", "INV-200"]
    assert len(numbers(client, url, auth)) == 4


def test_pages_join_up(client, db_session, business, url, auth, seeded):
    same_day = make_counterparty(db_session, business, "Same Day")
    for number in ("S-1", "S-2", "S-3"):  # ties on issue_date: id decides
        make_invoice(db_session, business, same_day, number=number,
                     issue_date=dt.date(2026, 2, 1))  # fmt: skip
    everything = numbers(client, url, auth)

    seen, cursor = [], None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = client.get(url, params=params, headers=auth).json()
        seen += [item["invoice_number"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == everything and len(seen) == 7


@pytest.mark.parametrize(
    "cursor", ["nonsense", "bm9wZQ==", "MjAyNi0wMS0wMXxub3QtYS11dWlk"]
)
def test_a_bad_cursor_is_400(client, url, auth, cursor):
    response = client.get(url, params={"cursor": cursor}, headers=auth)
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid cursor"}


def test_from_after_to_is_422(client, url, auth):
    response = client.get(
        url, params={"from": "2026-02-02", "to": "2026-02-01"}, headers=auth
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "'from' must be on or before 'to'"}


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 201}, {"status": "paid"}, {"q": ""}]
)
def test_bad_list_parameters_are_422(client, url, auth, params):
    assert client.get(url, params=params, headers=auth).status_code == 422


# --- read --------------------------------------------------------------------


def test_read(client, db_session, url, auth, invoice):
    file = make_invoice_file(db_session, invoice, size_bytes=2048)
    response = client.get(f"{url}/{invoice.id}", headers=auth)
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(invoice.id) and data["has_file"] is True
    assert data["file"] == {
        "id": str(file.id),
        "filename": "invoice.xlsx",
        "content_type": file.content_type,
        "size_bytes": 2048,
        "uploaded_at": data["file"]["uploaded_at"],
    }
    assert file.storage_path not in response.text
    assert "storage_path" not in response.text and "sha256" not in response.text


def read(client, url, auth, invoice) -> dict:
    response = client.get(f"{url}/{invoice.id}", headers=auth)
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(
    ("full_name", "shown"),
    [("Ana Reyes", "Ana Reyes"), (None, None), ("   ", None)],
    ids=["named", "no name", "blank name"],
)
def test_read_names_the_creator(
    client, db_session, business, url, auth, full_name, shown
):
    creator = make_user(db_session)
    creator.full_name = full_name
    invoice = make_invoice(
        db_session,
        business,
        make_counterparty(db_session, business),
        created_by=creator,
    )
    assert read(client, url, auth, invoice)["created_by_name"] == shown


def test_read_without_a_creator(client, url, auth, invoice):
    # No creator recorded, or the user was deleted (created_by is set to NULL).
    assert read(client, url, auth, invoice)["created_by_name"] is None


def test_read_counts_confirmed_matches_only(client, db_session, business, url, auth):
    invoice = make_invoice(
        db_session, business, make_counterparty(db_session, business)
    )
    assert read(client, url, auth, invoice)["matched_transaction_count"] == 0
    account = make_financial_account(db_session, business)
    for status in (MatchStatus.CONFIRMED, MatchStatus.CONFIRMED, MatchStatus.REJECTED):
        make_match(
            db_session, invoice, make_transaction(db_session, account), status=status
        )
    assert read(client, url, auth, invoice)["matched_transaction_count"] == 2


# --- edit --------------------------------------------------------------------


def patch(client, url, auth, invoice, **json):
    return client.patch(f"{url}/{invoice.id}", json=json, headers=auth)


def test_edit(client, url, auth, invoice):
    response = patch(client, url, auth, invoice, total="250.50", notes=" Paid late ")
    assert response.status_code == 200
    data = response.json()
    assert Decimal(data["total"]) == Decimal("250.50")
    assert data["notes"] == "Paid late"
    assert data["invoice_number"] == invoice.invoice_number  # untouched


def test_edit_clears_due_date_and_notes_with_null(client, url, auth, invoice):
    patch(client, url, auth, invoice, notes="something")
    response = patch(client, url, auth, invoice, due_date=None, notes=None)
    assert response.status_code == 200
    assert (response.json()["due_date"], response.json()["notes"]) == (None, None)


def test_edit_moves_to_another_counterparty(client, url, auth, invoice):
    before = str(invoice.counterparty_id)
    response = patch(client, url, auth, invoice, counterparty_name="Brand New Inc.")
    assert response.json()["counterparty_name"] == "Brand New Inc."
    assert response.json()["counterparty_id"] != before


def test_edit_total_below_matched_is_409(client, db_session, business, url, auth):
    matched = matched_invoice(db_session, business, "50")
    response = patch(client, url, auth, matched, total="49.99")
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Total can't be below the amount already matched"
    }
    assert patch(client, url, auth, matched, total="50.00").status_code == 200


@pytest.mark.parametrize("changes", [{"direction": "receivable"}, {"currency": "USD"}])
def test_direction_and_currency_are_locked_once_matched(
    client, db_session, business, url, auth, invoice, changes
):
    matched = matched_invoice(db_session, business, "1")
    response = patch(client, url, auth, matched, **changes)
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Direction and currency can't change once the invoice is matched"
    }
    # Unchanged values are allowed while locked; unmatched invoices may change.
    same = patch(client, url, auth, matched, direction="payable", currency="cad")
    assert same.status_code == 200
    assert patch(client, url, auth, invoice, **changes).status_code == 200


def test_edit_due_before_issue_is_422(client, url, auth, invoice):
    response = patch(client, url, auth, invoice, issue_date="2026-12-20")
    assert response.status_code == 422  # the stored due date is 2026-12-15
    assert patch(client, url, auth, invoice, due_date="2026-11-14").status_code == 422


def test_edit_into_a_duplicate_is_409(client, db_session, business, url, auth, invoice):
    other = make_invoice(
        db_session,
        business,
        db_session.get(Counterparty, invoice.counterparty_id),
        number="INV-2",
    )
    response = patch(client, url, auth, other, invoice_number=invoice.invoice_number)
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "duplicate_invoice_number",
        "message": DUPLICATE_MESSAGE,
        "invoice_id": str(invoice.id),
    }
    db_session.refresh(other)  # the session is still usable; nothing changed
    assert other.invoice_number == "INV-2"


@pytest.mark.parametrize(
    "json",
    [
        {},
        {"total": None},
        {"currency": None},
        {"direction": None},
        {"counterparty_name": None},
        {"total": "0"},
        {"id": str(uuid.uuid4())},
    ],
)
def test_invalid_edit_is_422(client, url, auth, invoice, json):
    assert patch(client, url, auth, invoice, **json).status_code == 422


# --- delete ------------------------------------------------------------------


def test_delete(client, db_session, url, auth, invoice, fake_storage):
    response = client.delete(f"{url}/{invoice.id}", headers=auth)
    assert response.status_code == 204
    assert client.get(f"{url}/{invoice.id}", headers=auth).status_code == 404
    assert count(db_session, Counterparty) == 1  # the counterparty stays
    assert fake_storage.deleted == []  # no file, no Storage call


def test_delete_removes_the_file_row_and_object(
    client, db_session, url, auth, invoice, fake_storage
):
    file = make_invoice_file(db_session, invoice)
    fake_storage.objects[file.storage_path] = (b"PK", "x")
    assert client.delete(f"{url}/{invoice.id}", headers=auth).status_code == 204
    assert count(db_session, InvoiceFile) == 0
    assert fake_storage.objects == {}


def test_a_storage_failure_on_delete_is_logged_not_fatal(
    client, db_session, url, auth, invoice, fake_storage, caplog
):
    file_id, invoice_id = make_invoice_file(db_session, invoice).id, invoice.id
    fake_storage.failing = {"delete"}
    with caplog.at_level(logging.WARNING):
        response = client.delete(f"{url}/{invoice.id}", headers=auth)
    assert response.status_code == 204
    assert db_session.get(Invoice, invoice_id) is None
    (record,) = [r for r in caplog.records if "Leftover" in r.getMessage()]
    assert record.getMessage() == (
        f"Leftover invoice file object: invoice {invoice_id}, file {file_id}"
    )


def test_a_matched_invoice_cannot_be_deleted(
    client, db_session, business, url, auth, fake_storage
):
    matched = matched_invoice(db_session, business, "0.01")
    response = client.delete(f"{url}/{matched.id}", headers=auth)
    assert response.status_code == 409
    assert response.json() == {"detail": "Unmatch this invoice before deleting it"}
    assert db_session.get(Invoice, matched.id) is not None
