"""Unit tests for the pure half of services/plaid_sync.py: no database, no
network. A FakePlaid plays scripted /transactions/sync pages and errors.
"""

import datetime as dt
from decimal import Decimal

import pytest

from autoledge.services.plaid import PlaidServiceError, SyncPage
from autoledge.services.plaid_sync import (
    MUTATION_DURING_PAGINATION,
    collect_changes,
    transaction_values,
)


def page(
    added=(),
    modified=(),
    removed=(),
    accounts=(),
    next_cursor="c1",
    has_more=False,
    status="INITIAL_UPDATE_COMPLETE",
):
    return SyncPage(
        list(added),
        list(modified),
        list(removed),
        list(accounts),
        next_cursor,
        has_more,
        status,
    )


def txn(txn_id, amount="12.34", **overrides):
    values = {
        "transaction_id": txn_id,
        "account_id": "acc-1",
        "amount": Decimal(amount),
        "iso_currency_code": "CAD",
        "date": dt.date(2026, 11, 1),
        "pending": False,
        "name": "COFFEE SHOP",
        "original_description": "POS COFFEE SHOP 123",
        "merchant_name": "Coffee Shop",
        "category": "FOOD_AND_DRINK_COFFEE",
    }
    return values | overrides


def mutation():
    return PlaidServiceError(MUTATION_DURING_PAGINATION, "TRANSACTIONS_ERROR")


class FakePlaid:
    """Returns (or raises) the scripted steps in order; records each cursor."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.cursors = []

    def __call__(self, cursor):
        self.cursors.append(cursor)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def test_single_page():
    fake = FakePlaid(page(added=[txn("t1")], next_cursor="c1"))
    changes = collect_changes(fake, None)
    assert fake.cursors == [None]
    assert set(changes.upserts) == {"t1"}
    assert changes.next_cursor == "c1"


def test_follows_next_cursor_until_has_more_false():
    fake = FakePlaid(
        page(added=[txn("t1")], next_cursor="c1", has_more=True),
        page(added=[txn("t2")], next_cursor="c2"),
    )
    changes = collect_changes(fake, "c0")
    assert fake.cursors == ["c0", "c1"]
    assert set(changes.upserts) == {"t1", "t2"}
    assert changes.next_cursor == "c2"


def test_mutation_restarts_from_original_cursor_and_drops_partial_pages():
    fake = FakePlaid(
        page(added=[txn("t1")], next_cursor="c1", has_more=True),
        mutation(),
        page(added=[txn("t2")], next_cursor="c9"),
    )
    changes = collect_changes(fake, "c0")
    assert fake.cursors == ["c0", "c1", "c0"]
    assert set(changes.upserts) == {"t2"}
    assert changes.added_count == 1
    assert changes.next_cursor == "c9"


def test_mutation_gives_up_after_max_attempts():
    fake = FakePlaid(mutation(), mutation(), mutation())
    with pytest.raises(PlaidServiceError):
        collect_changes(fake, "c0")
    assert fake.cursors == ["c0", "c0", "c0"]


def test_other_plaid_errors_are_not_retried():
    fake = FakePlaid(PlaidServiceError("ITEM_LOGIN_REQUIRED", "ITEM_ERROR"))
    with pytest.raises(PlaidServiceError):
        collect_changes(fake, None)
    assert len(fake.cursors) == 1


def test_modified_after_added_keeps_latest_values():
    fake = FakePlaid(
        page(added=[txn("t1", "5.00")], has_more=True),
        page(modified=[txn("t1", "7.50")], next_cursor="c2"),
    )
    changes = collect_changes(fake, None)
    assert changes.upserts["t1"]["amount"] == Decimal("7.50")
    assert (changes.added_count, changes.modified_count) == (1, 1)


def test_removed_after_added_nets_to_removed():
    # A pending transaction that posts: Plaid removes the pending id.
    fake = FakePlaid(
        page(added=[txn("t1", pending=True)], has_more=True),
        page(removed=["t1"], next_cursor="c2"),
    )
    changes = collect_changes(fake, None)
    assert changes.upserts == {}
    assert changes.removed == {"t1"}


def test_readded_after_removed_is_an_upsert():
    fake = FakePlaid(
        page(removed=["t1"], has_more=True),
        page(added=[txn("t1")], next_cursor="c2"),
    )
    changes = collect_changes(fake, None)
    assert set(changes.upserts) == {"t1"}
    assert changes.removed == set()


def test_empty_next_cursor_is_saved_as_none():
    changes = collect_changes(FakePlaid(page(next_cursor="", status="NOT_READY")), None)
    assert changes.next_cursor is None
    assert changes.update_status == "NOT_READY"


def test_accounts_latest_page_wins():
    acc = {"account_id": "acc-1", "current": Decimal("10")}
    fake = FakePlaid(
        page(accounts=[acc], has_more=True),
        page(accounts=[acc | {"current": Decimal("20")}], next_cursor="c2"),
    )
    assert collect_changes(fake, None).accounts["acc-1"]["current"] == Decimal("20")


def test_update_status_from_last_page():
    fake = FakePlaid(
        page(has_more=True, status="INITIAL_UPDATE_COMPLETE"),
        page(status="HISTORICAL_UPDATE_COMPLETE"),
    )
    assert collect_changes(fake, None).update_status == "HISTORICAL_UPDATE_COMPLETE"


@pytest.mark.parametrize("amount", ["12.34", "-250.00"])
def test_mapping_keeps_plaid_sign(amount):
    assert transaction_values(txn("t1", amount))["amount"] == Decimal(amount)


def test_mapping_prefers_original_description():
    assert transaction_values(txn("t1"))["description"] == "POS COFFEE SHOP 123"


def test_mapping_falls_back_to_name_then_empty():
    assert (
        transaction_values(txn("t1", original_description=None))["description"]
        == "COFFEE SHOP"
    )
    no_text = txn("t1", original_description=None, name=None)
    assert transaction_values(no_text)["description"] == ""


def test_mapping_fields():
    values = transaction_values(
        txn("t1", pending=True, merchant_name=None, category=None)
    )
    assert values == {
        "amount": Decimal("12.34"),
        "currency": "CAD",
        "date": dt.date(2026, 11, 1),
        "pending": True,
        "description": "POS COFFEE SHOP 123",
        "merchant_name": None,
        "category": None,
    }
