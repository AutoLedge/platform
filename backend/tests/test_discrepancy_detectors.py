"""Unit tests for the pure discrepancy detectors: no database.

The default invoice is a payable CAD invoice of 100.00 issued 2026-11-01, due
2026-11-30, so its payment window ends 2026-12-14 and it counts as overdue
from 2026-12-15 (more than 14 days past due).
"""

import datetime as dt
import subprocess
import sys
import uuid
from decimal import Decimal

import pytest

from autoledge.services import discrepancies as d
from autoledge.services.reconciliation import InvoiceView, TransactionView

D = Decimal


def day(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def inv(n=1, **changes) -> InvoiceView:
    values = {
        "id": uuid.UUID(int=n),
        "direction": "payable",
        "currency": "CAD",
        "total": D("100.00"),
        "matched": D("0"),
        "issue_date": day("2026-11-01"),
        "due_date": day("2026-11-30"),
        "counterparty_normalized": "acme supplies",
    }
    return InvoiceView(**(values | changes))


def txn(n=1001, **changes) -> TransactionView:
    values = {
        "id": uuid.UUID(int=n),
        "amount": D("100.00"),
        "currency": "CAD",
        "date": day("2026-11-20"),
        "pending": False,
        "removed": False,
        "marked": False,
        "merchant_name": "Acme Supplies",
        "description": "POS ACME SUPPLIES 1234",
        "allocated": D("0"),
    }
    return TransactionView(**(values | changes))


def test_detectors_import_nothing_from_the_database_layer():
    code = (
        "import sys, autoledge.services.discrepancies; "
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "('sqlalchemy', 'psycopg', 'logging') or m.startswith('autoledge.db') "
        "or m.startswith('autoledge.models')]; print(bad)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


# --- short paid ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("matched", "today", "expected"),
    [
        (D("99.00"), day("2026-12-15"), d.LOW),  # 1% short: a fee
        (D("95.00"), day("2026-12-15"), d.MEDIUM),
        (D("50.00"), day("2026-12-15"), d.HIGH),
        (D("95.00"), day("2026-12-14"), None),  # the window's last day
        (D("100.00"), day("2027-01-30"), None),  # fully paid
        (D("0"), day("2027-01-30"), None),  # nothing paid: that's overdue
    ],
)
def test_short_paid(matched, today, expected):
    found = d.short_paid([inv(matched=matched)], today)
    assert [f.severity for f in found] == ([expected] if expected else [])
    if expected:
        assert found[0].kind == d.SHORT_PAID
        assert found[0].amount == D("100.00") - matched
        assert found[0].invoice_ids == (uuid.UUID(int=1),)


def test_short_paid_uses_the_window_without_a_due_date():
    invoice = inv(matched=D("90.00"), due_date=None)  # window ends 2026-12-16
    assert d.short_paid([invoice], day("2026-12-16")) == []
    assert len(d.short_paid([invoice], day("2026-12-17"))) == 1


# --- overpaid -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"allocated": D("99.00")}, d.LOW),
        ({"allocated": D("60.00")}, d.MEDIUM),
        ({"allocated": D("100.00")}, None),  # fully allocated
        ({"allocated": D("0")}, None),  # unmatched: not a discrepancy
        ({"allocated": D("60.00"), "pending": True}, None),
        ({"allocated": D("60.00"), "removed": True}, None),
        ({"allocated": D("60.00"), "amount": D("-100.00")}, d.MEDIUM),  # money in
    ],
)
def test_overpaid(changes, expected):
    found = d.overpaid([txn(**changes)])
    assert [f.severity for f in found] == ([expected] if expected else [])
    if expected:
        assert found[0].amount == D("100.00") - changes["allocated"]
        assert found[0].transaction_ids == (uuid.UUID(int=1001),)


# --- overdue ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("today", "expected", "days"),
    [
        (day("2026-12-14"), None, None),  # 14 days past due: still in grace
        (day("2026-12-15"), d.LOW, 15),
        (day("2026-12-31"), d.MEDIUM, 31),
        (day("2027-01-30"), d.HIGH, 61),
    ],
)
def test_overdue_unpaid(today, expected, days):
    found = d.overdue_unpaid([inv()], today)
    assert [f.severity for f in found] == ([expected] if expected else [])
    if expected:
        assert found[0].days == days
        assert found[0].amount == D("100.00")


def test_overdue_ignores_partly_paid_invoices():
    assert d.overdue_unpaid([inv(matched=D("10.00"))], day("2027-01-30")) == []


def test_overdue_without_a_due_date_counts_from_the_usual_window():
    invoice = inv(due_date=None)  # 45 days after issue: 2026-12-16
    assert d.overdue_unpaid([invoice], day("2026-12-30")) == []
    assert d.overdue_unpaid([invoice], day("2026-12-31"))[0].days == 15


# --- duplicates ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "flagged"),
    [
        ({}, True),
        ({"issue_date": day("2026-11-08")}, True),  # 7 days apart
        ({"issue_date": day("2026-11-09")}, False),  # 8 days apart
        ({"total": D("100.01")}, False),
        ({"counterparty_normalized": "other co"}, False),
        ({"direction": "receivable"}, False),
        ({"currency": "USD"}, False),
    ],
)
def test_duplicate_invoices(changes, flagged):
    found = d.duplicate_invoices([inv(1), inv(2, **changes)])
    assert len(found) == (1 if flagged else 0)
    if flagged:
        assert found[0].invoice_ids == (uuid.UUID(int=1), uuid.UUID(int=2))
        assert found[0].amount == D("100.00")
        assert found[0].severity == d.MEDIUM


def test_duplicate_invoices_both_paid_is_high():
    found = d.duplicate_invoices([inv(1, matched=D("100")), inv(2, matched=D("5"))])
    assert found[0].severity == d.HIGH


def test_monthly_invoices_of_the_same_amount_are_not_duplicates():
    invoices = [inv(n, issue_date=day(f"2026-{n:02d}-01")) for n in range(1, 13)]
    assert d.duplicate_invoices(invoices) == []


@pytest.mark.parametrize(
    ("changes", "flagged"),
    [
        ({}, True),
        ({"date": day("2026-11-23")}, True),  # 3 days apart
        ({"date": day("2026-11-24")}, False),
        ({"amount": D("100.50")}, False),
        ({"amount": D("-100.00")}, False),  # money in, not out
        ({"merchant_name": "Other Co"}, False),
        ({"merchant_name": "ACME supplies!"}, True),  # same words
        ({"pending": True}, False),
        ({"removed": True}, False),
        ({"marked": True}, False),
    ],
)
def test_duplicate_payments(changes, flagged):
    found = d.duplicate_payments([txn(1001), txn(1002, **changes)])
    assert len(found) == (1 if flagged else 0)
    if flagged:
        assert found[0].transaction_ids == (uuid.UUID(int=1001), uuid.UUID(int=1002))
        assert found[0].amount == D("100.00")


def test_payments_without_a_payee_are_not_compared():
    blank = {"merchant_name": None, "description": None}
    assert d.duplicate_payments([txn(1001, **blank), txn(1002, **blank)]) == []


def test_three_close_payments_give_every_pair():
    payments = [txn(1001), txn(1002), txn(1003, date=day("2026-11-21"))]
    assert len(d.duplicate_payments(payments)) == 3


# --- unusual transactions ---------------------------------------------------


USUAL = ["100.00", "102.00", "98.00", "101.00", "99.00"]  # median 100, MAD 1


def history(amounts, start=2001, **changes):
    return [txn(start + i, amount=D(a), **changes) for i, a in enumerate(amounts)]


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("150.00", d.HIGH),  # z = 33.7
        ("106.00", d.MEDIUM),  # z = 4.0
        ("103.00", None),  # z = 2.0
        ("94.00", d.MEDIUM),  # unusually small counts too
    ],
)
def test_unusual_against_the_payee_history(amount, expected):
    found = d.unusual_transactions([*history(USUAL), txn(1001, amount=D(amount))])
    flagged = [f for f in found if f.transaction_ids == (uuid.UUID(int=1001),)]
    assert [f.severity for f in flagged] == ([expected] if expected else [])
    if expected:
        assert flagged[0].amount == abs(D(amount) - D("100.00"))
        assert "payee" in flagged[0].detail
    assert len(found) == len(flagged)


def test_too_little_history_is_not_judged():
    found = d.unusual_transactions([*history(USUAL[:4]), txn(1001, amount=D("900"))])
    assert found == []


def test_falls_back_to_the_category_history():
    others = [
        txn(2001 + i, amount=D(a), merchant_name=f"Vendor {i}", category="RENT")
        for i, a in enumerate(USUAL)
    ]
    odd = txn(1001, amount=D("150.00"), category="RENT")
    found = d.unusual_transactions([*others, odd])
    assert [f.transaction_ids for f in found] == [(uuid.UUID(int=1001),)]
    assert "category" in found[0].detail


def test_only_the_same_direction_and_currency_are_compared():
    refunds = [txn(2001 + i, amount=-D(a)) for i, a in enumerate(USUAL)]
    usd = [txn(3001 + i, amount=D(a), currency="USD") for i, a in enumerate(USUAL)]
    assert d.unusual_transactions([*refunds, *usd, txn(1001, amount=D("150"))]) == []


def test_identical_history_flags_only_large_changes():
    flat = ["50.00"] * 5
    assert d.unusual_transactions([*history(flat), txn(1001, amount=D("90"))]) == []
    found = d.unusual_transactions([*history(flat), txn(1001, amount=D("120"))])
    assert [f.severity for f in found] == [d.HIGH]


def test_pending_and_removed_transactions_are_ignored():
    for changes in ({"pending": True}, {"removed": True}):
        odd = txn(1001, amount=D("150.00"), **changes)
        assert d.unusual_transactions([*history(USUAL), odd]) == []


# --- detect -------------------------------------------------------------------


def test_detect_orders_by_severity_then_kind_and_ignores_input_order():
    invoices = [
        inv(1, matched=D("99.00"), counterparty_normalized="a"),
        inv(2, counterparty_normalized="b"),
        inv(3, matched=D("40.00"), counterparty_normalized="c"),
    ]
    transactions = [txn(1001, allocated=D("60.00"))]
    today = day("2027-01-30")
    found = d.detect(invoices, transactions, today)
    assert [(f.severity, f.kind) for f in found] == [
        (d.HIGH, d.OVERDUE_UNPAID),
        (d.HIGH, d.SHORT_PAID),
        (d.MEDIUM, d.OVERPAID),
        (d.LOW, d.SHORT_PAID),
    ]
    assert d.detect(invoices[::-1], transactions, today) == found


def test_key_is_the_kind_and_the_sorted_record_ids():
    flag = d.Discrepancy(
        kind="x",
        severity=d.LOW,
        invoice_ids=(uuid.UUID(int=2),),
        transaction_ids=(uuid.UUID(int=1),),
        amount=D("1"),
        currency="CAD",
        detail="",
    )
    assert flag.key == f"x:{uuid.UUID(int=1)}:{uuid.UUID(int=2)}"
