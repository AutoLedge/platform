"""`uv run seed-invoices` (N21.7), run through main() on the rolled-back
test session: never against the dev database."""

import datetime as dt
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from autoledge import seed
from autoledge.models import Invoice, MatchStatus, ReconciliationMatch
from autoledge.schemas.invoice import InvoiceCreate
from autoledge.services import reconciliation_store
from autoledge.services.invoice_parser import parse_invoice
from tests.factories import (
    make_business,
    make_financial_account,
    make_match,
    make_transaction,
    make_user,
)

FIXTURE = Path(__file__).parent / "fixtures" / "invoice_template_v1.xlsx"
MARKED_AT = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


@pytest.fixture
def business(db_session):
    return make_business(db_session, make_user(db_session))


@pytest.fixture
def transactions(db_session, business):
    """Money out and in, a same-amount pair a week apart, and rows the seed
    must ignore. Returns the ones it should copy."""
    account = make_financial_account(db_session, business)

    def txn(amount, day, merchant, **kw):
        return make_transaction(
            db_session,
            account,
            amount=Decimal(amount),
            date=dt.date(2026, 11, day),
            merchant_name=merchant,
            **kw,
        )

    copied = [
        txn("123.45", 3, "Office Depot"),
        txn("89.10", 5, None, description="POS 4421 GREEN LEAF CATERING #77"),
        txn("-2500.00", 7, "Client Payment"),
        txn("-640.00", 9, "Riverside Dental"),
    ]
    rent = [txn("1850.00", 1, "Landlord Inc"), txn("1850.00", 8, "Landlord Inc")]
    txn("55.00", 10, "Pending Co", pending=True)
    txn("66.00", 10, "Removed Co", removed_at=MARKED_AT)
    txn("77.00", 10, "Fee Co", no_invoice_marked_at=MARKED_AT)
    txn("88.00", 10, "No Currency Co", currency=None)
    return copied, rent


def run(db_session, business, tmp_path, *args):
    return seed.main([str(business.id), "--out", str(tmp_path), *args], db_session)


def seeded(db_session, business):
    return {
        i.invoice_number: i
        for i in db_session.scalars(
            select(Invoice).where(Invoice.business_id == business.id)
        )
    }


def test_refuses_outside_development(
    db_session, business, tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(seed.settings, "ENVIRONMENT", "production")
    assert run(db_session, business, tmp_path) == 1
    assert "only when ENVIRONMENT is development" in capsys.readouterr().out
    assert seeded(db_session, business) == {}


def test_refuses_an_unknown_business(db_session, tmp_path, capsys):
    unknown = uuid.uuid4()
    assert seed.main([str(unknown), "--out", str(tmp_path)], db_session) == 1
    assert "No business has this id" in capsys.readouterr().out


def test_creates_invoices_and_workbooks(
    db_session, business, transactions, tmp_path, capsys
):
    copied, rent = transactions
    assert run(db_session, business, tmp_path) == 0

    invoices = seeded(db_session, business)
    assert all(number.startswith("SEED-") for number in invoices)
    assert len(invoices) == len(copied) + 2 + 4  # copies, recurring, unpaid
    by_number = {f"SEED-{t.id.hex[:8].upper()}": t for t in copied}
    for number, txn in by_number.items():
        invoice = invoices[number]
        assert invoice.total == abs(txn.amount)
        assert invoice.currency == txn.currency
        assert invoice.direction.value == (
            "payable" if txn.amount > 0 else "receivable"
        )
        assert invoice.issue_date < txn.date <= invoice.due_date + dt.timedelta(14)
    for i, txn in enumerate(rent, start=1):
        bill = invoices[f"SEED-RECUR-{i}"]
        assert (bill.total, bill.due_date) == (txn.amount, txn.date)
    assert (
        invoices["SEED-RECUR-1"].counterparty_id
        == invoices["SEED-RECUR-2"].counterparty_id
    )
    overdue = [n for n, i in invoices.items() if i.due_date < dt.date.today()]
    assert "SEED-OPEN-1" in overdue and "SEED-OPEN-2" not in overdue

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        f"{n}.xlsx" for n in invoices
    )
    out = capsys.readouterr().out
    assert out.startswith(f"Created {len(invoices)} invoices, skipped 0")
    assert "123.45" not in out and "Office" not in out  # counts only


def test_is_idempotent(db_session, business, transactions, tmp_path, capsys):
    run(db_session, business, tmp_path)
    count = len(seeded(db_session, business))
    second = tmp_path / "second"
    assert run(db_session, business, second) == 0
    assert len(seeded(db_session, business)) == count
    assert f"Created 0 invoices, skipped {count}" in capsys.readouterr().out
    assert not second.exists()


def test_remove_keeps_confirmed_matches(
    db_session, business, transactions, tmp_path, capsys
):
    copied, _ = transactions
    run(db_session, business, tmp_path)
    invoices = seeded(db_session, business)
    paid = invoices[f"SEED-{copied[0].id.hex[:8].upper()}"]
    rejected = invoices[f"SEED-{copied[1].id.hex[:8].upper()}"]
    make_match(db_session, paid, copied[0])
    make_match(db_session, rejected, copied[1], status=MatchStatus.REJECTED)

    assert run(db_session, business, tmp_path, "--remove") == 0

    assert list(seeded(db_session, business)) == [paid.invoice_number]
    assert db_session.scalars(select(ReconciliationMatch.status)).all() == [
        MatchStatus.CONFIRMED
    ]
    assert (
        f"Removed {len(invoices) - 1} seed invoices; kept 1" in capsys.readouterr().out
    )


def test_package_template_equals_the_test_fixture():
    assert seed.template_bytes() == FIXTURE.read_bytes()


@pytest.mark.parametrize("direction", ["payable", "receivable"])
def test_workbooks_parse_back_without_warnings(direction):
    data = InvoiceCreate(
        counterparty_name="Green Leaf Catering",
        direction=direction,
        invoice_number="SEED-0A1B2C3D",
        issue_date=dt.date(2026, 10, 20),
        due_date=dt.date(2026, 11, 12),
        currency="USD",
        total=Decimal("1234.56"),
        notes=seed.NOTES,
    )
    parsed = parse_invoice(seed.workbook(seed.template_bytes(), data, "Test Co"))
    assert parsed.warnings == []
    assert (
        parsed.direction,
        parsed.invoice_number,
        parsed.issue_date,
        parsed.due_date,
        parsed.currency,
        parsed.counterparty_name,
        parsed.total,
    ) == (
        direction,
        "SEED-0A1B2C3D",
        dt.date(2026, 10, 20),
        dt.date(2026, 11, 12),
        "USD",
        "Green Leaf Catering",
        Decimal("1234.56"),
    )


def test_seeded_invoices_are_suggested(db_session, business, transactions, tmp_path):
    """Every copied transaction is suggested for its own invoice, and the two
    same-amount bills pair by closeness to their due dates."""
    copied, rent = transactions
    run(db_session, business, tmp_path)
    invoices = seeded(db_session, business)
    expected = {(invoices[f"SEED-{t.id.hex[:8].upper()}"].id, t.id) for t in copied} | {
        (invoices[f"SEED-RECUR-{i}"].id, t.id) for i, t in enumerate(rent, start=1)
    }
    found = reconciliation_store.suggestions(db_session, business.id).items
    assert {(s.invoice_id, s.transaction_id) for s in found} == expected
