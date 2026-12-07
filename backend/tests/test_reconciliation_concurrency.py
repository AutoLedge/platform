"""Decisions racing on real, committed sessions (N21.3).

Each race starts two threads at a barrier, each calling the service in its
own session and committing. The row locks (invoice, then transaction) must
let exactly one win and give the other the error a person would see if they
had come second. Each race runs ROUNDS times on fresh rows.
"""

import threading
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from autoledge.models import (
    Business,
    FinancialAccount,
    Invoice,
    MatchStatus,
    ReconciliationMatch,
    Transaction,
)
from autoledge.services import reconciliation_store as store
from tests.factories import (
    make_business,
    make_counterparty,
    make_financial_account,
    make_invoice,
    make_transaction,
    make_user,
)

ROUNDS = 20
CONFIRMED = MatchStatus.CONFIRMED


@pytest.fixture
def setup(committed):
    """(business_id, user_id, new_rows), where new_rows(invoices=[totals],
    transactions=[amounts]) commits fresh rows and returns their ids."""
    with committed() as db:
        user = make_user(db)
        business = make_business(db, user)
        account = make_financial_account(db, business)
        db.commit()
        business_id, user_id, account_id = business.id, user.id, account.id
    rounds = iter(range(10_000))

    def new_rows(invoices=(), transactions=()):
        n = next(rounds)
        with committed() as db:
            business = db.get_one(Business, business_id)
            account = db.get_one(FinancialAccount, account_id)
            counterparty = make_counterparty(db, business, f"Race Co {n}")
            invoice_ids = [
                make_invoice(
                    db, business, counterparty, number=f"R{n}-{i}", total=Decimal(t)
                ).id
                for i, t in enumerate(invoices)
            ]
            txn_ids = [
                make_transaction(db, account, amount=Decimal(a)).id
                for a in transactions
            ]
            db.commit()
        return invoice_ids, txn_ids

    return business_id, user_id, new_rows


def race(committed, *calls):
    """Run each call(db) in its own thread and session, all released at once.
    Returns, per call, None if it committed or the exception it raised."""
    barrier = threading.Barrier(len(calls))
    results: list[BaseException | None] = [None] * len(calls)

    def run(i, call):
        with committed() as db:
            try:
                barrier.wait(timeout=10)
                call(db)
                db.commit()
            except BaseException as exc:  # reported, not swallowed
                db.rollback()
                results[i] = exc

    threads = [
        threading.Thread(target=run, args=(i, call)) for i, call in enumerate(calls)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive(), "a racing call never finished (deadlock?)"
    return results


def one_won(results, error=store.ConflictError) -> int:
    """The winner's index; the loser must have raised `error`."""
    winners = [i for i, result in enumerate(results) if result is None]
    assert len(winners) == 1, results
    loser = results[1 - winners[0]]
    assert isinstance(loser, error), repr(loser)
    return winners[0]


def test_two_transactions_racing_for_one_invoice(committed, setup):
    business_id, user_id, new_rows = setup
    for _ in range(ROUNDS):
        [invoice_id], txn_ids = new_rows(["100.00"], ["70.00", "50.00"])
        amounts = [Decimal("70.00"), Decimal("50.00")]  # together above 100
        results = race(
            committed,
            *(
                lambda db, t=t, a=a: store.decide(
                    db, business_id, user_id, invoice_id, t, CONFIRMED, a
                )
                for t, a in zip(txn_ids, amounts, strict=True)
            ),
        )
        winner = one_won(results)
        assert "left on the invoice" in results[1 - winner].message
        with committed() as db:
            assert db.get_one(Invoice, invoice_id).amount_matched == amounts[winner]


def test_two_invoices_racing_for_one_transaction(committed, setup):
    business_id, user_id, new_rows = setup
    for _ in range(ROUNDS):
        totals = [Decimal("70.00"), Decimal("50.00")]  # together above 100
        invoice_ids, [txn_id] = new_rows(totals, ["100.00"])
        results = race(
            committed,
            *(
                lambda db, i=i, a=a: store.decide(
                    db, business_id, user_id, i, txn_id, CONFIRMED, a
                )
                for i, a in zip(invoice_ids, totals, strict=True)
            ),
        )
        winner = one_won(results)
        assert "left of the transaction" in results[1 - winner].message
        with committed() as db:
            allocated = db.scalar(
                select(func.sum(ReconciliationMatch.amount)).where(
                    ReconciliationMatch.transaction_id == txn_id
                )
            )
        assert allocated == totals[winner]


def test_a_confirm_racing_a_mark(committed, setup):
    business_id, user_id, new_rows = setup
    for _ in range(ROUNDS):
        [invoice_id], [txn_id] = new_rows(["100.00"], ["100.00"])
        results = race(
            committed,
            lambda db: store.decide(
                db, business_id, user_id, invoice_id, txn_id, CONFIRMED
            ),
            lambda db: store.mark_no_invoice(db, business_id, user_id, txn_id),
        )
        winner = one_won(results)
        with committed() as db:
            marked = db.get_one(Transaction, txn_id).no_invoice_marked_at is not None
            matches = db.scalar(
                select(func.count()).where(ReconciliationMatch.transaction_id == txn_id)
            )
        # Never both: either matched and unmarked, or marked and unmatched.
        assert (matches, marked) == ((1, False) if winner == 0 else (0, True))
