"""Discrepancies, database half: open_discrepancies, resolve and reopen.
Which data gives which flag is proven by the detector tests; these prove the
loading, the decisions and the write-offs against a real database."""

import datetime as dt
import uuid
from decimal import Decimal

import pytest

from autoledge.models import DiscrepancyResolution, ResolutionAction
from autoledge.services import discrepancies as d
from autoledge.services import discrepancy_store as store
from autoledge.services.reconciliation_store import InvalidError, NotFoundError
from tests.factories import (
    make_business,
    make_counterparty,
    make_financial_account,
    make_invoice,
    make_match,
    make_transaction,
    make_user,
)

D = Decimal
TODAY = dt.date(2027, 3, 1)  # every default invoice is long past due by then


@pytest.fixture
def owner(db_session):
    return make_user(db_session)


@pytest.fixture
def business(db_session, owner):
    return make_business(db_session, owner)


@pytest.fixture
def account(db_session, business):
    return make_financial_account(db_session, business)


def invoice(db_session, business, name="Vendor", number="INV-1", **values):
    return make_invoice(
        db_session,
        business,
        make_counterparty(db_session, business, name),
        number=number,
        **values,
    )


def paid(db_session, business, account, invoice_total="100.00", paid="95.00", txn=None):
    """A payable invoice matched to a payment of `paid`."""
    inv = invoice(db_session, business, total=D(invoice_total))
    payment = make_transaction(db_session, account, amount=D(txn or paid))
    make_match(db_session, inv, payment, amount=D(paid))
    inv.amount_matched = D(paid)
    db_session.flush()
    return inv, payment


def kinds(db_session, business):
    return sorted(
        i.kind for i in store.open_discrepancies(db_session, business.id, TODAY).items
    )


def only(db_session, business, kind):
    [item] = [
        i
        for i in store.open_discrepancies(db_session, business.id, TODAY).items
        if i.kind == kind
    ]
    return item


def resolve(db_session, business, owner, key, action, note=None, amount=None):
    return store.resolve(
        db_session, business.id, key, action, note, owner.id, TODAY, amount
    )


# --- reading --------------------------------------------------------------------


def test_an_empty_business_has_none(db_session, business):
    found = store.open_discrepancies(db_session, business.id, TODAY)
    assert found.items == []


def test_rows_named_by_each_discrepancy_are_loaded(db_session, business, account):
    inv, payment = paid(db_session, business, account)
    found = store.open_discrepancies(db_session, business.id, TODAY)
    [short] = found.items
    assert short.kind == d.SHORT_PAID
    assert found.invoices[inv.id].counterparty_name == "Vendor"
    assert found.transactions[payment.id].view.allocated == D("95.00")


def test_another_business_is_never_seen(db_session, business, owner):
    other = make_business(db_session, owner, name="Other")
    invoice(db_session, other)
    assert store.open_discrepancies(db_session, business.id, TODAY).items == []


def test_the_category_reaches_the_detectors(db_session, business, account):
    for i in range(5):
        make_transaction(
            db_session,
            account,
            amount=D("100.00"),
            merchant_name=f"Landlord {i}",
            category="RENT_AND_UTILITIES_RENT",
            date=dt.date(2026, 6, 1) + dt.timedelta(days=30 * i),
        )
    odd = make_transaction(
        db_session,
        account,
        amount=D("900.00"),
        merchant_name="New Landlord",
        category="RENT_AND_UTILITIES_RENT",
    )
    item = only(db_session, business, d.UNUSUAL_TRANSACTION)
    assert item.transaction_ids == (odd.id,)
    assert "category" in item.detail


# --- resolving ------------------------------------------------------------------


def test_a_write_off_settles_the_invoice(db_session, business, account, owner):
    inv, _ = paid(db_session, business, account)
    key = only(db_session, business, d.SHORT_PAID).key
    resolution = resolve(
        db_session, business, owner, key, ResolutionAction.WRITE_OFF, "Bank fee"
    )
    db_session.refresh(inv)
    assert inv.amount_written_off == D("5.00")
    assert inv.reconciliation_status == "matched"
    assert (resolution.amount, resolution.invoice_id, resolution.note) == (
        D("5.00"),
        inv.id,
        "Bank fee",
    )
    assert resolution.resolved_by == owner.id and resolution.resolved_at is not None
    assert kinds(db_session, business) == []


def test_a_partial_write_off_leaves_the_rest_open(db_session, business, account, owner):
    inv, _ = paid(db_session, business, account, paid="90.00")
    key = only(db_session, business, d.SHORT_PAID).key
    resolve(
        db_session, business, owner, key, ResolutionAction.WRITE_OFF, amount=D("4.00")
    )
    db_session.refresh(inv)
    assert inv.amount_written_off == D("4.00")
    assert inv.reconciliation_status == "partial"


@pytest.mark.parametrize("amount", [D("0"), D("-1"), D("10.01")])
def test_a_write_off_amount_must_fit(db_session, business, account, owner, amount):
    paid(db_session, business, account, paid="90.00")
    key = only(db_session, business, d.SHORT_PAID).key
    with pytest.raises(InvalidError):
        resolve(
            db_session, business, owner, key, ResolutionAction.WRITE_OFF, amount=amount
        )


def test_paid_outside_closes_an_overdue_invoice(db_session, business, owner):
    late = invoice(db_session, business)
    key = only(db_session, business, d.OVERDUE_UNPAID).key
    resolve(
        db_session, business, owner, key, ResolutionAction.PAID_OUTSIDE, "Paid in cash"
    )
    db_session.refresh(late)
    assert late.amount_written_off == D("100.00")
    assert late.reconciliation_status == "matched"


def test_credit_records_an_overpayment(db_session, business, account, owner):
    paid(db_session, business, account, paid="100.00", txn="150.00")
    key = only(db_session, business, d.OVERPAID).key
    resolution = resolve(db_session, business, owner, key, ResolutionAction.CREDIT)
    assert resolution.amount == D("50.00") and resolution.invoice_id is None
    assert d.OVERPAID not in kinds(db_session, business)


def test_not_a_duplicate(db_session, business, owner):
    cp = make_counterparty(db_session, business, "Dup Co")
    make_invoice(
        db_session,
        business,
        cp,
        number="A",
        due_date=None,
        issue_date=dt.date(2027, 2, 20),
    )
    make_invoice(
        db_session,
        business,
        cp,
        number="B",
        due_date=None,
        issue_date=dt.date(2027, 2, 22),
    )
    key = only(db_session, business, d.DUPLICATE_INVOICE).key
    resolve(db_session, business, owner, key, ResolutionAction.NOT_DUPLICATE)
    assert kinds(db_session, business) == []


def test_expected_silences_an_unusual_amount(db_session, business, account, owner):
    for i in range(5):
        make_transaction(
            db_session,
            account,
            amount=D("20.00"),
            date=dt.date(2026, 6, 1) + dt.timedelta(days=10 * i),
        )
    make_transaction(db_session, account, amount=D("500.00"))
    key = only(db_session, business, d.UNUSUAL_TRANSACTION).key
    resolve(db_session, business, owner, key, ResolutionAction.EXPECTED)
    assert d.UNUSUAL_TRANSACTION not in kinds(db_session, business)


def test_dismiss_needs_a_note(db_session, business, owner):
    invoice(db_session, business)
    key = only(db_session, business, d.OVERDUE_UNPAID).key
    for note in (None, "", "   "):
        with pytest.raises(InvalidError):
            resolve(db_session, business, owner, key, ResolutionAction.DISMISS, note)
    resolution = resolve(
        db_session, business, owner, key, ResolutionAction.DISMISS, "  Disputed  "
    )
    assert resolution.note == "Disputed"
    assert kinds(db_session, business) == []


@pytest.mark.parametrize(
    "action",
    [
        ResolutionAction.WRITE_OFF,
        ResolutionAction.CREDIT,
        ResolutionAction.NOT_DUPLICATE,
        ResolutionAction.EXPECTED,
    ],
)
def test_the_action_must_fit_the_kind(db_session, business, owner, action):
    invoice(db_session, business)
    key = only(db_session, business, d.OVERDUE_UNPAID).key
    with pytest.raises(InvalidError):
        resolve(db_session, business, owner, key, action)


def test_only_a_write_off_takes_an_amount(db_session, business, owner):
    invoice(db_session, business)
    key = only(db_session, business, d.OVERDUE_UNPAID).key
    with pytest.raises(InvalidError):
        resolve(
            db_session,
            business,
            owner,
            key,
            ResolutionAction.DISMISS,
            "x",
            amount=D("1"),
        )


def test_unknown_or_resolved_keys_are_not_found(db_session, business, owner):
    invoice(db_session, business)
    with pytest.raises(NotFoundError):
        resolve(
            db_session,
            business,
            owner,
            f"overdue_unpaid:{uuid.uuid4()}",
            ResolutionAction.DISMISS,
            "x",
        )
    key = only(db_session, business, d.OVERDUE_UNPAID).key
    resolve(db_session, business, owner, key, ResolutionAction.DISMISS, "x")
    with pytest.raises(NotFoundError):
        resolve(db_session, business, owner, key, ResolutionAction.DISMISS, "again")


def test_a_key_from_another_business_is_not_found(db_session, business, owner):
    other = make_business(db_session, owner, name="Other")
    invoice(db_session, other)
    key = store.open_discrepancies(db_session, other.id, TODAY).items[0].key
    with pytest.raises(NotFoundError):
        resolve(db_session, business, owner, key, ResolutionAction.DISMISS, "x")


# --- the audit trail and reopening ---------------------------------------------------


def test_resolutions_are_newest_first(db_session, business, owner):
    invoice(db_session, business, name="A", number="A")
    invoice(db_session, business, name="B", number="B")
    keys = [
        i.key for i in store.open_discrepancies(db_session, business.id, TODAY).items
    ]
    for key in keys:
        resolve(db_session, business, owner, key, ResolutionAction.DISMISS, "x")
    trail = store.resolutions(db_session, business.id)
    assert len(trail) == 2
    assert trail[0].resolved_at >= trail[1].resolved_at


def test_reopen_takes_the_write_off_back(db_session, business, account, owner):
    inv, _ = paid(db_session, business, account)
    key = only(db_session, business, d.SHORT_PAID).key
    resolve(db_session, business, owner, key, ResolutionAction.WRITE_OFF)
    store.reopen(db_session, business.id, key)
    db_session.refresh(inv)
    assert inv.amount_written_off == 0
    assert inv.reconciliation_status == "partial"
    assert kinds(db_session, business) == [d.SHORT_PAID]
    assert db_session.query(DiscrepancyResolution).count() == 0


def test_reopen_without_a_resolution_is_not_found(db_session, business):
    with pytest.raises(NotFoundError):
        store.reopen(db_session, business.id, "short_paid:nothing")


def test_deleting_an_invoice_deletes_its_resolutions(db_session, business, owner):
    late = invoice(db_session, business)
    key = only(db_session, business, d.OVERDUE_UNPAID).key
    resolve(db_session, business, owner, key, ResolutionAction.PAID_OUTSIDE)
    db_session.delete(late)
    db_session.flush()
    db_session.expire_all()
    assert store.resolutions(db_session, business.id) == []
