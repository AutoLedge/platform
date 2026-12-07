"""Suggestions and the candidates lists (N21.4)."""

import base64
import datetime as dt
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import event

from autoledge.models import InvoiceDirection, MatchStatus
from autoledge.services import reconciliation_store as store
from autoledge.services.reconciliation import MAX_CANDIDATES
from tests.factories import (
    make_business,
    make_counterparty,
    make_financial_account,
    make_invoice,
    make_transaction,
    make_user,
)

MARKED = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
MONEY = {"total", "remaining", "amount"}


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
def base(business):
    return f"/businesses/{business.id}"


@pytest.fixture
def account(db_session, business):
    return make_financial_account(db_session, business)


@pytest.fixture
def new_invoice(db_session, business):
    """new_invoice(total="100.00", name=..., **make_invoice overrides): payable,
    CAD, issued 2026-11-15, due 2026-12-15. The default name shares "acme"
    and "supplies" with the default transaction text."""
    numbers = iter(range(1000))
    counterparties = {}

    def build(total="100.00", name="Acme Supplies", **overrides):
        if name not in counterparties:
            counterparties[name] = make_counterparty(db_session, business, name)
        return make_invoice(
            db_session,
            business,
            counterparties[name],
            number=f"INV-{next(numbers)}",
            total=Decimal(total),
            **overrides,
        )

    return build


@pytest.fixture
def new_txn(db_session, account):
    """new_txn(amount="100.00", **overrides): posted, CAD, money out,
    2026-11-20, "Acme Supplies"."""

    def build(amount="100.00", **overrides):
        return make_transaction(
            db_session, account, amount=Decimal(amount), **overrides
        )

    return build


def suggestions(client, base, auth, **params) -> dict:
    response = client.get(
        f"{base}/reconciliation/suggestions", params=params, headers=auth
    )
    assert response.status_code == 200, response.text
    return response.json()


def pairs(page: dict) -> list[tuple[str, str]]:
    return [(i["invoice"]["id"], i["transaction"]["id"]) for i in page["items"]]


def ids(*rows) -> tuple[str, ...]:
    return tuple(str(row.id) for row in rows)


def confirm(client, base, auth, invoice, txn, **extra):
    body = {
        "invoice_id": str(invoice.id),
        "transaction_id": str(txn.id),
        "decision": "confirmed",
    } | extra
    response = client.post(f"{base}/reconciliation/matches", json=body, headers=auth)
    assert response.status_code == 201, response.text
    return response.json()


def count_statements(db_session, call) -> int:
    statements = []

    def counter(*args):
        statements.append(args)

    connection = db_session.connection()
    event.listen(connection, "before_cursor_execute", counter)
    try:
        call()
    finally:
        event.remove(connection, "before_cursor_execute", counter)
    return len(statements)


# --- suggestions --------------------------------------------------------------


def test_a_good_pair_is_suggested(client, base, auth, new_invoice, new_txn):
    invoice = new_invoice(name="Acme Supplies Ltd", due_date=None)
    txn = new_txn()
    page = suggestions(client, base, auth)
    assert page["next_cursor"] is None
    [item] = page["items"]
    assert {k: v for k, v in item["invoice"].items() if k not in MONEY} == {
        "id": str(invoice.id),
        "invoice_number": invoice.invoice_number,
        "counterparty_name": "Acme Supplies Ltd",
        "direction": "payable",
        "currency": "CAD",
        "issue_date": "2026-11-15",
        "due_date": None,
    }
    assert {k: v for k, v in item["transaction"].items() if k not in MONEY} == {
        "id": str(txn.id),
        "date": "2026-11-20",
        "currency": "CAD",
        "description": "POS ACME SUPPLIES 1234",
        "merchant_name": "Acme Supplies",
    }
    assert Decimal(item["invoice"]["total"]) == Decimal("100.00")
    assert Decimal(item["invoice"]["remaining"]) == Decimal("100.00")
    assert Decimal(item["transaction"]["amount"]) == Decimal("100.00")
    assert Decimal(item["transaction"]["remaining"]) == Decimal("100.00")
    assert Decimal(item["amount"]) == Decimal("100.00")
    assert item["score"] == 92
    assert [r["code"] for r in item["reasons"]] == [
        "amount_exact",
        "date_in_window",
        "name_some_words",  # the factory's naive name keeps "ltd"
    ]


def test_ineligible_transactions_are_not_suggested(
    client, base, auth, new_invoice, new_txn
):
    new_invoice()
    new_txn(pending=True)
    new_txn(removed_at=MARKED)
    new_txn(no_invoice_marked_at=MARKED)
    new_txn(currency=None)
    new_txn(currency="USD")
    new_txn("-100.00")  # money in can't pay a payable invoice
    assert suggestions(client, base, auth)["items"] == []


def test_decided_pairs_are_not_suggested_again(
    client, base, auth, new_invoice, new_txn
):
    rejected, txn = new_invoice(), new_txn()
    confirm(client, base, auth, rejected, txn, decision="rejected")
    # Both have 150 left afterwards: still an exact amount, but decided (and
    # 150 fits neither side of the rejected pair).
    partial, other_txn = new_invoice("300.00"), new_txn("300.00")
    confirm(client, base, auth, partial, other_txn, amount="150.00")
    assert suggestions(client, base, auth)["items"] == []


def test_pages_join_up_and_a_cursor_survives_a_decision(
    client, db_session, business, base, auth, new_invoice, new_txn
):
    # Five pairs; a different amount for each, so only the diagonal fits.
    rows = [(new_invoice(f"10{i}.00"), new_txn(f"10{i}.00")) for i in range(5)]
    full = pairs(suggestions(client, base, auth, limit=100))
    assert sorted(full) == sorted(ids(*row) for row in rows)
    summary = client.get(f"{base}/reconciliation/summary", headers=auth).json()
    assert summary["open_suggestions"] == len(full) == 5

    first = suggestions(client, base, auth, limit=2)
    seen = pairs(first)
    # Confirm a pair already seen: the cursor still works, nothing is skipped.
    invoice_id, txn_id = seen[0]
    client.post(
        f"{base}/reconciliation/matches",
        json={
            "invoice_id": invoice_id,
            "transaction_id": txn_id,
            "decision": "confirmed",
        },
        headers=auth,
    )
    cursor = first["next_cursor"]
    while cursor:
        page = suggestions(client, base, auth, limit=2, cursor=cursor)
        seen += pairs(page)
        cursor = page["next_cursor"]
    assert seen == full


@pytest.mark.parametrize(
    "cursor",
    ["nonsense", base64.urlsafe_b64encode(b"-92|0|not-a-uuid|x").decode()],
)
def test_a_bad_cursor_is_400(client, base, auth, cursor):
    response = client.get(
        f"{base}/reconciliation/suggestions", params={"cursor": cursor}, headers=auth
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid cursor"}


def test_reads_run_a_constant_number_of_queries(
    db_session, business, new_invoice, new_txn
):
    rows = [(new_invoice(f"10{i}.00"), new_txn(f"10{i}.00")) for i in range(6)]
    invoice, txn = rows[0]
    store.decide(
        db_session, business.id, None, invoice.id, txn.id, MatchStatus.REJECTED
    )

    def run(call):
        return count_statements(db_session, lambda: call(db_session, business.id))

    assert run(store.suggestions) == 3
    assert run(lambda db, b: store.invoice_candidates(db, b, invoice.id)) == 3
    assert run(lambda db, b: store.transaction_candidates(db, b, txn.id)) == 3


# --- candidates ---------------------------------------------------------------


def test_invoice_candidates(client, db_session, base, auth, new_invoice, new_txn):
    invoice = new_invoice()
    exact = new_txn()
    rejected = new_txn("100.00", merchant_name=None, description="TRANSFER")
    poor = new_txn("37.50", date=dt.date(2027, 6, 1))  # name words only
    new_txn(pending=True)
    new_txn(currency="USD")
    stranger = make_user(db_session)
    other = make_business(db_session, stranger)
    make_transaction(db_session, make_financial_account(db_session, other))
    confirm(client, base, auth, invoice, rejected, decision="rejected")

    response = client.get(f"{base}/invoices/{invoice.id}/candidates", headers=auth)
    assert response.status_code == 200
    items = response.json()["items"]
    assert [i["transaction"]["id"] for i in items] == [
        str(exact.id),  # amount 60, date 25, every name word 15
        str(rejected.id),  # 85: amount and date
        str(poor.id),  # name words only
    ]
    assert [i["score"] for i in items] == [100, 85, 15]
    assert Decimal(items[0]["suggested_amount"]) == Decimal("100.00")
    assert items[0]["existing_match"] is None
    assert Decimal(items[1]["suggested_amount"]) == 0
    assert items[1]["existing_match"]["status"] == "rejected"
    assert items[1]["existing_match"]["amount"] is None
    assert Decimal(items[2]["suggested_amount"]) == Decimal("37.50")


def test_transaction_candidates(client, base, auth, new_invoice, new_txn):
    txn = new_txn("150.00")
    paid = new_invoice("50.00")
    # Fully matched: decided, still listed. The transaction has 100 left,
    # which is what the exact-amount invoice is compared with.
    confirm(client, base, auth, paid, txn)
    exact = new_invoice("100.00")
    poor = new_invoice("400.00", name="Unrelated Co")
    new_invoice(currency="USD")
    new_invoice(direction=InvoiceDirection.RECEIVABLE)

    response = client.get(f"{base}/transactions/{txn.id}/candidates", headers=auth)
    items = response.json()["items"]
    assert [i["invoice"]["id"] for i in items] == list(ids(exact, paid, poor))
    assert [i["score"] for i in items] == [100, 40, 25]  # paid: date and name
    assert items[1]["existing_match"]["status"] == "confirmed"
    assert Decimal(items[1]["existing_match"]["amount"]) == Decimal("50.00")
    assert Decimal(items[1]["suggested_amount"]) == 0
    assert Decimal(items[2]["suggested_amount"]) == Decimal("100.00")


def test_candidates_are_capped(client, base, auth, new_invoice, new_txn):
    invoice = new_invoice()
    for _ in range(MAX_CANDIDATES + 10):
        new_txn("1.00")
    response = client.get(f"{base}/invoices/{invoice.id}/candidates", headers=auth)
    assert len(response.json()["items"]) == MAX_CANDIDATES == 50


def test_candidates_not_found(client, db_session, base, auth, new_txn):
    stranger = make_user(db_session)
    other = make_business(db_session, stranger)
    other_invoice = make_invoice(
        db_session, other, make_counterparty(db_session, other)
    )
    other_txn = make_transaction(db_session, make_financial_account(db_session, other))
    removed = new_txn(removed_at=MARKED)
    for path in [
        f"/invoices/{other_invoice.id}/candidates",
        f"/transactions/{other_txn.id}/candidates",
        f"/transactions/{removed.id}/candidates",
    ]:
        response = client.get(base + path, headers=auth)
        assert response.status_code == 404, path


@pytest.mark.parametrize(
    "path",
    [
        "/reconciliation/suggestions",
        "/invoices/{id}/candidates",
        "/transactions/{id}/candidates",
    ],
)
def test_access(client, db_session, base, headers_for, path):
    url = base + path.format(id=uuid.uuid4())
    assert client.get(url).status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    response = client.get(url, headers=headers_for(stranger))
    assert response.status_code == 404
    assert response.json() == {"detail": "Business not found"}
