"""Needs attention (N21.5): GET .../reconciliation/needs-attention, the
summary's count and the manual sync's notice. Which change gives which
reason is proven by the engine tests; these prove the database half."""

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import text

from autoledge.api.routes.reconciliation import build_summary
from autoledge.models import InvoiceDirection, MatchStatus
from autoledge.services import plaid_sync, reconciliation_store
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

REMOVED_AT = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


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
    return f"/businesses/{business.id}/reconciliation/needs-attention"


@pytest.fixture
def account(db_session, business):
    return make_financial_account(db_session, business)


def confirmed(db_session, business, account, number="P1", amount="100.00", **txn):
    """A payable invoice of `amount` CAD, fully paid by a confirmed match."""
    invoice = make_invoice(
        db_session,
        business,
        make_counterparty(db_session, business, f"Vendor {number}"),
        number=number,
        direction=InvoiceDirection.PAYABLE,
        currency="CAD",
        total=Decimal(amount),
        amount_matched=Decimal(amount),
    )
    transaction = txn.pop("transaction", None) or make_transaction(
        db_session, account, amount=Decimal(amount), **txn
    )
    match = make_match(db_session, invoice, transaction, amount=Decimal(amount))
    return invoice, transaction, match


def change(db_session, transaction, **values):
    for name, value in values.items():
        setattr(transaction, name, value)
    db_session.flush()


@pytest.mark.parametrize(
    ("values", "reasons"),
    [
        ({"removed_at": REMOVED_AT}, ["transaction_removed"]),
        ({"amount": Decimal("99.99")}, ["amount_changed"]),
        ({"currency": "USD"}, ["currency_changed"]),
        ({"currency": None}, ["currency_changed"]),
        ({"amount": Decimal("-100.00")}, ["direction_changed"]),
        ({"pending": True}, ["now_pending"]),
        (
            {"removed_at": REMOVED_AT, "currency": "USD", "pending": True},
            ["transaction_removed", "currency_changed", "now_pending"],
        ),
    ],
)
def test_each_change_is_listed_with_its_reasons(
    client, db_session, business, account, url, auth, values, reasons
):
    invoice, transaction, match = confirmed(db_session, business, account)
    assert client.get(url, headers=auth).json() == {"items": [], "total": 0}

    change(db_session, transaction, **values)
    data = client.get(url, headers=auth).json()

    assert data["total"] == 1
    [item] = data["items"]
    assert item["match_id"] == str(match.id)
    assert item["reasons"] == reasons
    assert Decimal(item["amount"]) == Decimal("100.00")
    assert item["invoice"]["id"] == str(invoice.id)
    assert item["invoice"]["counterparty_name"] == "Vendor P1"
    assert item["transaction"]["id"] == str(transaction.id)


def test_undoing_the_change_clears_it(client, db_session, business, account, url, auth):
    _, transaction, _ = confirmed(db_session, business, account)
    change(db_session, transaction, removed_at=REMOVED_AT)
    assert client.get(url, headers=auth).json()["total"] == 1
    change(db_session, transaction, removed_at=None)  # the bank re-added it
    assert client.get(url, headers=auth).json()["total"] == 0


def test_only_this_business_confirmed_matches_newest_first(
    client, db_session, business, account, url, auth
):
    # One transaction paying two invoices: lowering it flags both matches.
    shared = make_transaction(db_session, account, amount=Decimal("100.00"))
    _, _, older = confirmed(
        db_session, business, account, "P1", "60.00", transaction=shared
    )
    _, _, newer = confirmed(
        db_session, business, account, "P2", "40.00", transaction=shared
    )
    older.decided_at = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
    newer.decided_at = dt.datetime(2026, 11, 2, tzinfo=dt.UTC)
    change(db_session, shared, amount=Decimal("90.00"))

    # A rejection on a removed transaction is never listed.
    rejected_invoice, _, _ = confirmed(db_session, business, account, "P3")
    removed = make_transaction(db_session, account, removed_at=REMOVED_AT)
    make_match(db_session, rejected_invoice, removed, status=MatchStatus.REJECTED)

    # Nor is another business's flagged match.
    other_owner = make_user(db_session)
    other = make_business(db_session, other_owner)
    confirmed(
        db_session,
        other,
        make_financial_account(db_session, other),
        removed_at=REMOVED_AT,
    )

    data = client.get(url, headers=auth).json()
    assert [i["match_id"] for i in data["items"]] == [str(newer.id), str(older.id)]
    assert all(i["reasons"] == ["amount_changed"] for i in data["items"])
    assert build_summary(db_session, business.id).needs_attention == data["total"] == 2


def test_access(client, db_session, url, headers_for):
    assert client.get(url).status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    assert client.get(url, headers=headers_for(stranger)).status_code == 404


# --- the manual sync's notice ---------------------------------------------------


@pytest.fixture
def item(db_session, business):
    return make_plaid_item(db_session, business)


@pytest.fixture
def sync_url(business, item):
    return f"/businesses/{business.id}/plaid/items/{item.id}/sync"


@pytest.fixture
def fake_sync(monkeypatch):
    """Replaces Plaid's side of the sync: each call removes the transactions
    in `removing` (as a Plaid removal would) and commits, like sync_item."""
    removing = []

    def sync(db, item):
        for transaction in removing:
            transaction.removed_at = REMOVED_AT
        removed = len(removing)
        removing.clear()
        db.commit()
        return plaid_sync.SyncResult(added=0, modified=0, removed=removed)

    monkeypatch.setattr(plaid_sync, "sync_item", sync)
    return removing


def test_sync_reports_new_and_total(
    client, db_session, business, account, sync_url, auth, fake_sync
):
    response = client.post(sync_url, headers=auth)
    assert response.json()["needs_attention"] == {"new": 0, "total": 0}

    _, transaction, _ = confirmed(db_session, business, account)
    fake_sync.append(transaction)
    data = client.post(sync_url, headers=auth).json()
    assert data["needs_attention"] == {"new": 1, "total": 1}
    assert (data["added"], data["modified"], data["removed"]) == (0, 0, 1)
    assert data["item"]["institution_name"] == "Test Bank"

    data = client.post(sync_url, headers=auth).json()
    assert data["needs_attention"] == {"new": 0, "total": 1}


def test_sync_result_survives_a_failing_check(
    client,
    db_session,
    business,
    account,
    sync_url,
    auth,
    fake_sync,
    monkeypatch,
    caplog,
):
    """The check after the sync fails with a real database error: the response
    still carries the sync result, and the session is usable again."""
    _, transaction, _ = confirmed(db_session, business, account)
    fake_sync.append(transaction)
    real = reconciliation_store.needs_attention_ids
    calls = []

    def fail_after_sync(db, business_id):
        calls.append(business_id)
        if len(calls) == 2:
            db.execute(text("select 1 / 0"))
        return real(db, business_id)

    monkeypatch.setattr(reconciliation_store, "needs_attention_ids", fail_after_sync)
    response = client.post(sync_url, headers=auth)

    assert response.status_code == 200
    data = response.json()
    assert data["needs_attention"] is None
    assert data["removed"] == 1
    assert data["item"]["institution_name"] == "Test Bank"
    [record] = [r for r in caplog.records if "Needs attention" in r.getMessage()]
    assert record.getMessage().endswith(sync_url.rsplit("/", 2)[1])
    db_session.refresh(transaction)
    assert transaction.removed_at == REMOVED_AT  # the sync's work was kept
