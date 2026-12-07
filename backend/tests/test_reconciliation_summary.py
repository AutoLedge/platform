"""GET /businesses/{id}/reconciliation/summary (N21.1)."""

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import event

from autoledge.api.routes.reconciliation import build_summary
from autoledge.models import InvoiceDirection, MatchStatus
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

PAST, FUTURE = dt.date(2026, 1, 31), dt.date(2099, 12, 31)
PAYABLE, RECEIVABLE = InvoiceDirection.PAYABLE, InvoiceDirection.RECEIVABLE


@pytest.fixture
def owner(db_session):
    return make_user(db_session)


@pytest.fixture
def business(db_session, owner):
    return make_business(db_session, owner)


@pytest.fixture
def url(business):
    return f"/businesses/{business.id}/reconciliation/summary"


@pytest.fixture
def auth(owner, headers_for):
    return headers_for(owner)


def invoice(
    db_session, business, number, direction, currency, total, matched="0", due=FUTURE
):
    counterparty = make_counterparty(db_session, business, f"Vendor {number}")
    return make_invoice(
        db_session,
        business,
        counterparty,
        number=number,
        direction=direction,
        currency=currency,
        total=Decimal(total),
        amount_matched=Decimal(matched),
        issue_date=dt.date(2026, 1, 1),
        due_date=due,
    )


def build_dataset(db_session, business, owner):
    """Every case the summary distinguishes. Expected values are computed by
    hand in test_counts_and_amounts."""
    p1 = invoice(db_session, business, "P1", PAYABLE, "CAD", "100.00")
    p2 = invoice(db_session, business, "P2", PAYABLE, "CAD", "200.00", "50.00", PAST)
    p3 = invoice(db_session, business, "P3", PAYABLE, "CAD", "80.00", "80.00", PAST)
    invoice(db_session, business, "R1", RECEIVABLE, "CAD", "300.00", due=None)
    r2 = invoice(db_session, business, "R2", RECEIVABLE, "USD", "500.00", "100.00")
    invoice(db_session, business, "P4", PAYABLE, "USD", "40.00", due=PAST)

    account = make_financial_account(db_session, business)

    def txn(amount, currency="CAD", **kw):
        return make_transaction(
            db_session, account, amount=Decimal(amount), currency=currency, **kw
        )

    t1 = txn("120.00")  # partial: 50 allocated, 70 open
    make_match(db_session, p2, t1, amount=Decimal("50.00"))
    t2 = txn("80.00")  # matched
    make_match(db_session, p3, t2, amount=Decimal("80.00"))
    txn("-300.00")  # unmatched money in
    txn("25.00", pending=True)  # pending: excluded from amounts
    txn(
        "15.00",
        no_invoice_marked_at=dt.datetime(2026, 12, 1, tzinfo=dt.UTC),
        no_invoice_marked_by=owner.id,
    )  # marked: excluded from amounts
    txn("999.00", removed_at=dt.datetime(2026, 12, 1, tzinfo=dt.UTC))  # ignored
    txn("60.00", currency=None)  # unmatched, but no currency: no amount
    t8 = txn("-100.00", "USD")  # matched
    make_match(db_session, r2, t8, amount=Decimal("100.00"))
    t9 = txn("-250.50", "USD")  # a rejection doesn't allocate: unmatched
    make_match(db_session, r2, t9, status=MatchStatus.REJECTED)
    txn("10.25", "EUR")  # unmatched money out
    t11 = txn("40.00")  # split over two invoices: matched
    make_match(db_session, p1, t11, amount=Decimal("15.00"))
    make_match(db_session, p2, t11, amount=Decimal("25.00"))


def test_empty_business_is_all_zeros(client, url, auth):
    response = client.get(url, headers=auth)
    assert response.status_code == 200
    assert response.json() == {
        "invoices": {
            "total": 0,
            "unmatched": 0,
            "partial": 0,
            "matched": 0,
            "overdue": 0,
            "payable": 0,
            "receivable": 0,
        },
        "transactions": {
            "unmatched": 0,
            "partial": 0,
            "matched": 0,
            "no_invoice_needed": 0,
            "pending": 0,
        },
        "open_suggestions": 0,
        "needs_attention": 0,
        "amounts": [],
    }


def test_counts_and_amounts(client, db_session, business, owner, url, auth):
    # Another business's data, which must never show.
    other_owner = make_user(db_session)
    build_dataset(db_session, make_business(db_session, other_owner), other_owner)
    build_dataset(db_session, business, owner)

    data = client.get(url, headers=auth).json()

    assert data["invoices"] == {
        "total": 6,
        "unmatched": 3,  # P1, R1, P4
        "partial": 2,  # P2, R2
        "matched": 1,  # P3
        "overdue": 2,  # P2, P4 (P3 is past due but matched)
        "payable": 4,
        "receivable": 2,
    }
    assert data["transactions"] == {
        "unmatched": 4,  # -300 CAD, 60 no currency, -250.50 USD, 10.25 EUR
        "partial": 1,  # 120 with 50 allocated
        "matched": 3,  # 80, -100 USD, 40 split
        "no_invoice_needed": 1,
        "pending": 1,  # the removed one isn't counted at all
    }
    amounts = [
        {
            key: value if key == "currency" else Decimal(value)
            for key, value in entry.items()
        }
        for entry in data["amounts"]
    ]
    assert amounts == [
        {
            "currency": "CAD",
            "payables_outstanding": Decimal("250.00"),  # 100 + (200 - 50)
            "receivables_outstanding": Decimal("300.00"),
            "unmatched_money_out": Decimal("70.00"),  # 120 - 50
            "unmatched_money_in": Decimal("300.00"),
        },
        {
            "currency": "EUR",
            "payables_outstanding": Decimal("0"),
            "receivables_outstanding": Decimal("0"),
            "unmatched_money_out": Decimal("10.25"),
            "unmatched_money_in": Decimal("0"),
        },
        {
            "currency": "USD",
            "payables_outstanding": Decimal("40.00"),
            "receivables_outstanding": Decimal("400.00"),  # 500 - 100
            "unmatched_money_out": Decimal("0"),
            "unmatched_money_in": Decimal("250.50"),
        },
    ]


def test_amounts_are_exact_decimals(db_session, business):
    """Many small amounts that a float sum would get wrong."""
    account = make_financial_account(db_session, business)
    for _ in range(10):
        make_transaction(db_session, account, amount=Decimal("0.10"))
    summary = build_summary(db_session, business.id)
    assert summary.amounts[0].unmatched_money_out == Decimal("1.00")


def test_allocation_above_a_lowered_amount_counts_as_matched_and_zero_open(
    db_session, business
):
    """If the bank lowers an amount after matching, nothing goes negative."""
    p = invoice(db_session, business, "P1", PAYABLE, "CAD", "100.00", "100.00")
    account = make_financial_account(db_session, business)
    t = make_transaction(db_session, account, amount=Decimal("100.00"))
    make_match(db_session, p, t, amount=Decimal("100.00"))
    t.amount = Decimal("90.00")
    db_session.flush()
    summary = build_summary(db_session, business.id)
    assert summary.transactions.matched == 1
    assert summary.amounts == []


def test_zero_amount_transaction_is_neither_in_nor_out(db_session, business):
    make_transaction(
        db_session, make_financial_account(db_session, business), amount=Decimal("0")
    )
    summary = build_summary(db_session, business.id)
    assert summary.transactions.unmatched == 1
    assert summary.amounts == []


def test_a_constant_number_of_queries(db_session, business, owner):
    build_dataset(db_session, business, owner)
    statements = []

    def count(*args):
        statements.append(args)

    connection = db_session.connection()
    event.listen(connection, "before_cursor_execute", count)
    try:
        build_summary(db_session, business.id)
    finally:
        event.remove(connection, "before_cursor_execute", count)
    assert len(statements) == 8  # counts and amounts 4, suggestions 3, attention 1


def test_access(client, db_session, business, url, headers_for):
    assert client.get(url).status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    assert client.get(url, headers=headers_for(stranger)).status_code == 404
    member = make_user(db_session)
    add_member(db_session, business, member)
    assert client.get(url, headers=headers_for(member)).status_code == 200
