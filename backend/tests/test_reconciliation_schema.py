"""Reconciliation tables (N21.0): the rules the database itself enforces."""

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from autoledge.models import (
    Business,
    Invoice,
    MatchStatus,
    ReconciliationMatch,
    Transaction,
)
from autoledge.services import plaid_sync
from tests.factories import (
    make_business,
    make_counterparty,
    make_financial_account,
    make_invoice,
    make_match,
    make_plaid_item,
    make_transaction,
    make_user,
)


def assert_rejected(session, constraint, action):
    """The database refuses `action`, naming `constraint` (or one of a tuple of
    names); the session stays usable."""
    names = (constraint,) if isinstance(constraint, str) else constraint
    with pytest.raises(IntegrityError) as caught, session.begin_nested():
        action()
        session.flush()
    message = str(caught.value)
    assert any(name in message for name in names), message


@pytest.fixture
def setup(db_session):
    """(owner, business, invoice, transaction) in one business."""
    owner = make_user(db_session)
    business = make_business(db_session, owner)
    invoice = make_invoice(
        db_session, business, make_counterparty(db_session, business)
    )
    account = make_financial_account(db_session, business)
    return owner, business, invoice, make_transaction(db_session, account)


def _insert_raw(session, invoice, transaction, **columns):
    """Insert a match with raw SQL, so values the ORM enums would never send
    (unknown status or source) reach the database."""
    values = {
        "business_id": invoice.business_id,
        "invoice_id": invoice.id,
        "transaction_id": transaction.id,
        "amount": Decimal("10.00"),
        "status": "confirmed",
        "source": "manual",
    } | columns
    session.execute(
        text(
            "insert into reconciliation_matches "
            "(business_id, invoice_id, transaction_id, amount, status, source) "
            "values (:business_id, :invoice_id, :transaction_id, :amount, "
            ":status, :source)"
        ),
        values,
    )


def _count_matches(session, **where):
    stmt = select(func.count()).select_from(ReconciliationMatch)
    for column, value in where.items():
        stmt = stmt.where(getattr(ReconciliationMatch, column) == value)
    return session.scalar(stmt)


# --- table -------------------------------------------------------------------


# --- checks and the unique pair ----------------------------------------------


def test_one_decision_per_pair(db_session, setup):
    _, _, invoice, txn = setup
    make_match(db_session, invoice, txn)
    assert_rejected(
        db_session,
        "reconciliation_matches_invoice_id_transaction_id_key",
        lambda: make_match(db_session, invoice, txn, status=MatchStatus.REJECTED),
    )


@pytest.mark.parametrize("amount", [None, Decimal("0"), Decimal("-1.00")])
def test_confirmed_needs_a_positive_amount(db_session, setup, amount):
    _, _, invoice, txn = setup
    assert_rejected(
        db_session,
        "reconciliation_matches_confirmed_amount_check",
        lambda: make_match(db_session, invoice, txn, amount=amount),
    )


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("10.00"), Decimal("-1")])
def test_rejected_needs_a_null_amount(db_session, setup, amount):
    _, _, invoice, txn = setup
    assert_rejected(
        db_session,
        "reconciliation_matches_rejected_amount_check",
        lambda: make_match(
            db_session, invoice, txn, status=MatchStatus.REJECTED, amount=amount
        ),
    )


@pytest.mark.parametrize("score", [-1, 101])
def test_score_outside_0_to_100_is_rejected(db_session, setup, score):
    _, _, invoice, txn = setup
    assert_rejected(
        db_session,
        "reconciliation_matches_score_range_check",
        lambda: make_match(db_session, invoice, txn, score=score),
    )


@pytest.mark.parametrize(
    ("column", "constraint"),
    [
        ("status", "reconciliation_matches_status_check"),
        ("source", "reconciliation_matches_source_check"),
    ],
)
def test_unknown_status_or_source_is_rejected(db_session, setup, column, constraint):
    _, _, invoice, txn = setup
    assert_rejected(
        db_session,
        constraint,
        lambda: _insert_raw(db_session, invoice, txn, **{column: "maybe"}),
    )


# --- composite foreign keys --------------------------------------------------


@pytest.fixture
def two_businesses(db_session):
    owner = make_user(db_session)
    a = make_business(db_session, owner, "A")
    b = make_business(db_session, owner, "B")

    def build(business):
        invoice = make_invoice(
            db_session, business, make_counterparty(db_session, business)
        )
        txn = make_transaction(db_session, make_financial_account(db_session, business))
        return invoice, txn

    return (a, *build(a)), (b, *build(b))


def test_invoice_of_another_business_is_rejected(db_session, two_businesses):
    (a, _, txn_a), (_, invoice_b, _) = two_businesses
    assert_rejected(
        db_session,
        "reconciliation_matches_invoice_id_business_id_fkey",
        lambda: make_match(db_session, invoice_b, txn_a, business_id=a.id),
    )


def test_transaction_of_another_business_is_rejected(db_session, two_businesses):
    (_, invoice_a, _), (_, _, txn_b) = two_businesses
    assert_rejected(
        db_session,
        "reconciliation_matches_transaction_id_business_id_fkey",
        lambda: make_match(db_session, invoice_a, txn_b),
    )


def test_match_filed_under_a_third_business_is_rejected(db_session, two_businesses):
    (_, invoice_a, txn_a), (b, _, _) = two_businesses
    assert_rejected(
        db_session,
        (
            "reconciliation_matches_invoice_id_business_id_fkey",
            "reconciliation_matches_transaction_id_business_id_fkey",
        ),
        lambda: make_match(db_session, invoice_a, txn_a, business_id=b.id),
    )


# --- deletes -----------------------------------------------------------------


def test_deleting_an_invoice_deletes_its_matches(db_session, setup):
    _, _, invoice, txn = setup
    make_match(db_session, invoice, txn)
    db_session.execute(delete(Invoice).where(Invoice.id == invoice.id))
    assert _count_matches(db_session, transaction_id=txn.id) == 0


@pytest.mark.parametrize("status", list(MatchStatus))
def test_a_transaction_with_a_match_cannot_be_deleted(db_session, setup, status):
    _, _, invoice, txn = setup
    make_match(db_session, invoice, txn, status=status)
    assert_rejected(
        db_session,
        "reconciliation_matches_transaction_id_business_id_fkey",
        lambda: db_session.execute(delete(Transaction).where(Transaction.id == txn.id)),
    )


def test_deleting_a_business_deletes_everything(db_session, setup):
    """Invoices, transactions and matches of both statuses go in one statement:
    the transaction side's NO ACTION check runs after the cascade."""
    _, business, invoice, txn = setup
    make_match(db_session, invoice, txn, amount=Decimal("60.00"))
    second = make_invoice(
        db_session,
        business,
        make_counterparty(db_session, business, "Second Vendor"),
        number="INV-2",
    )
    make_match(db_session, second, txn, status=MatchStatus.REJECTED)
    db_session.execute(delete(Business).where(Business.id == business.id))
    assert _count_matches(db_session, business_id=business.id) == 0
    remaining = db_session.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.business_id == business.id)
    )
    assert remaining == 0


def test_deleting_the_deciding_user_keeps_the_match(db_session, setup):
    _, _, invoice, txn = setup
    decider = make_user(db_session)
    match = make_match(db_session, invoice, txn, decided_by=decider)
    db_session.execute(
        text("delete from auth.users where id = :id"), {"id": decider.id}
    )
    db_session.refresh(match)
    assert match.decided_by is None


# --- transactions: the no-invoice columns ------------------------------------


def test_deleting_the_marking_user_keeps_the_mark(db_session, setup):
    _, _, _, txn = setup
    marker = make_user(db_session)
    when = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    txn.no_invoice_marked_at = when
    txn.no_invoice_marked_by = marker.id
    db_session.flush()
    db_session.execute(text("delete from auth.users where id = :id"), {"id": marker.id})
    db_session.refresh(txn)
    assert txn.no_invoice_marked_by is None
    assert txn.no_invoice_marked_at == when


def test_sync_upsert_leaves_the_no_invoice_mark_alone(db_session):
    """Plaid `modified` rewrites the UPSERT_COLUMNS of an existing row; the
    member's No-invoice mark is not among them and must survive."""
    owner = make_user(db_session)
    business = make_business(db_session, owner)
    item = make_plaid_item(db_session, business)
    account = make_financial_account(db_session, business, item)
    when = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    txn = make_transaction(
        db_session,
        account,
        amount=Decimal("25.00"),
        no_invoice_marked_at=when,
        no_invoice_marked_by=owner.id,
    )
    changes = plaid_sync.SyncChanges(
        upserts={
            txn.plaid_transaction_id: {
                "transaction_id": txn.plaid_transaction_id,
                "account_id": account.plaid_account_id,
                "amount": Decimal("27.50"),
                "iso_currency_code": "CAD",
                "date": dt.date(2026, 11, 21),
                "pending": False,
                "name": "BANK FEE",
                "original_description": "MONTHLY ACCOUNT FEE",
                "merchant_name": None,
                "category": "BANK_FEES_OTHER_BANK_FEES",
            }
        },
        next_cursor="c1",
    )
    plaid_sync._apply_changes(db_session, item, changes, dt.datetime.now(dt.UTC))
    db_session.flush()
    db_session.refresh(txn)

    assert txn.amount == Decimal("27.5000")  # the upsert did run
    assert txn.description == "MONTHLY ACCOUNT FEE"
    assert txn.no_invoice_marked_at == when
    assert txn.no_invoice_marked_by == owner.id
