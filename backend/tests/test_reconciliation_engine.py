"""Unit tests for the pure reconciliation engine (N21.2): no database.

The default pair below is a perfect fit (100 points): a payable CAD invoice of
100.00 issued 2026-11-01, due 2026-11-30 (window 2026-11-01..2026-12-14), and
a posted 100.00 money-out transaction on 2026-11-20 from "Acme Supplies".
"""

import datetime as dt
import subprocess
import sys
import uuid
from decimal import Decimal

import pytest

from autoledge.services import reconciliation as engine
from autoledge.services.reconciliation import (
    InvoiceView,
    Score,
    TransactionView,
    allocation_problem,
    closeness_days,
    eligibility_problem,
    max_allocation,
    needs_attention_reasons,
    score_pair,
    select_suggestions,
    suggestion_sort_key,
)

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


def codes(score: Score) -> list[str]:
    return [reason.code for reason in score.reasons]


# --- constants ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("W_AMOUNT", 60),
        ("W_DATE_IN", 25),
        ("W_DATE_NEAR", 10),
        ("W_NAME_ALL", 15),
        ("W_NAME_SOME", 7),
        ("SUGGEST_THRESHOLD", 70),
        ("DUE_GRACE_DAYS", 14),
        ("NO_DUE_WINDOW_DAYS", 45),
        ("NEAR_BEFORE_DAYS", 7),
        ("NEAR_AFTER_DAYS", 14),
        ("MAX_CANDIDATES", 50),
    ],
)
def test_constants_are_pinned(name, value):
    assert getattr(engine, name) == value


def test_engine_imports_nothing_from_the_database_layer():
    """Imported alone in a fresh interpreter, the engine loads no database,
    model or logging module."""
    code = (
        "import sys, autoledge.services.reconciliation; "
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "('sqlalchemy', 'psycopg2', 'logging') "
        "or m.startswith(('autoledge.models', 'autoledge.db', 'autoledge.core'))]; "
        "print(bad)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


# --- eligibility -------------------------------------------------------------


@pytest.mark.parametrize(
    ("invoice", "transaction", "expected"),
    [
        (inv(), txn(), None),
        (inv(), txn(removed=True), "removed"),
        (inv(), txn(pending=True), "pending"),
        (inv(), txn(marked=True), "marked_no_invoice"),
        (inv(), txn(currency=None), "no_currency"),
        (inv(), txn(currency="USD"), "currency_mismatch"),
        # Payable needs money out (> 0), receivable money in (< 0); 0 fits neither.
        (inv(), txn(amount=D("-0.01")), "direction_mismatch"),
        (inv(), txn(amount=D("0")), "direction_mismatch"),
        (inv(direction="receivable"), txn(amount=D("-0.01")), None),
        (inv(direction="receivable"), txn(amount=D("0.01")), "direction_mismatch"),
        (inv(direction="receivable"), txn(amount=D("0")), "direction_mismatch"),
        # The order: the first problem that applies.
        (inv(), txn(removed=True, pending=True, marked=True), "removed"),
        (inv(), txn(pending=True, marked=True, currency=None), "pending"),
        (inv(), txn(marked=True, currency=None), "marked_no_invoice"),
        (inv(), txn(currency=None, amount=D("-1")), "no_currency"),
        (inv(), txn(currency="USD", amount=D("-1")), "currency_mismatch"),
    ],
)
def test_eligibility(invoice, transaction, expected):
    assert eligibility_problem(invoice, transaction) == expected


# --- score: amount -----------------------------------------------------------


@pytest.mark.parametrize(
    ("invoice", "transaction", "exact"),
    [
        (inv(), txn(), True),
        (inv(), txn(amount=D("100.01")), False),
        # A transaction partly allocated elsewhere is compared by what's left.
        (inv(), txn(amount=D("150.00"), allocated=D("50.00")), True),
        # An invoice partly paid is compared by what's left on it.
        (inv(matched=D("40.00")), txn(amount=D("60.00")), True),
        # Receivable: abs(amount) is compared.
        (inv(direction="receivable"), txn(amount=D("-100.00")), True),
        # Nothing left on either side is not an "exact" match.
        (inv(matched=D("100.00")), txn(allocated=D("100.00")), False),
    ],
)
def test_amount_exact(invoice, transaction, exact):
    assert ("amount_exact" in codes(score_pair(invoice, transaction))) is exact


# --- score: date -------------------------------------------------------------


@pytest.mark.parametrize(
    ("date", "code"),
    [
        ("2026-10-24", None),  # 8 days before the window
        ("2026-10-25", "date_near_window"),  # 7 days before
        ("2026-10-31", "date_near_window"),  # 1 day before
        ("2026-11-01", "date_in_window"),  # the issue date: window start
        ("2026-11-30", "date_in_window"),  # the due date
        ("2026-12-14", "date_in_window"),  # due + 14: window end
        ("2026-12-15", "date_near_window"),  # 1 day after
        ("2026-12-28", "date_near_window"),  # 14 days after
        ("2026-12-29", None),  # 15 days after
    ],
)
def test_date_window(date, code):
    found = [c for c in codes(score_pair(inv(), txn(date=day(date)))) if "date" in c]
    assert found == ([code] if code else [])


@pytest.mark.parametrize(
    ("date", "code"),
    [
        ("2026-12-16", "date_in_window"),  # issue + 45: window end
        ("2026-12-17", "date_near_window"),  # issue + 46
    ],
)
def test_date_window_without_a_due_date(date, code):
    score = score_pair(inv(due_date=None), txn(date=day(date)))
    found = [c for c in codes(score) if "date" in c]
    assert found == ([code] if code else [])


# --- score: name -------------------------------------------------------------


@pytest.mark.parametrize(
    ("counterparty", "merchant", "description", "code"),
    [
        ("acme supplies", "Acme Supplies", "", "name_all_words"),
        ("acme supplies", None, "POS ACME SUPPLIES 1234", "name_all_words"),
        ("acme supplies", "Acme", None, "name_some_words"),
        ("acme supplies", "Staples", "POS STAPLES 99", None),
        # The words may be split between the merchant name and description.
        ("acme supplies", "Acme", "SUPPLIES DEPOT", "name_all_words"),
        # Accents and case are folded on the transaction side.
        ("cafe deja vu", "CAFÉ DÉJÀ VU", None, "name_all_words"),
        # Legal words in the bank text don't get in the way.
        ("acme supplies", None, "E-TRANSFER ACME SUPPLIES LTD.", "name_all_words"),
        # Punctuation splits words.
        ("acme supplies", None, "ACME*SUPPLIES-123", "name_all_words"),
        # "&" reads as "and", as in normalize_name.
        ("smith and sons", "Smith & Sons", None, "name_all_words"),
        # A word must match whole, not as part of another.
        ("acme", "Acmeco", None, None),
        # An empty counterparty name scores nothing.
        ("", "Acme Supplies", "ACME", None),
    ],
)
def test_name(counterparty, merchant, description, code):
    score = score_pair(
        inv(counterparty_normalized=counterparty),
        txn(merchant_name=merchant, description=description),
    )
    found = [c for c in codes(score) if c.startswith("name")]
    assert found == ([code] if code else [])


# --- score: totals -----------------------------------------------------------


def test_a_perfect_pair_scores_100_with_reasons_in_order():
    score = score_pair(inv(), txn())
    assert score.points == 100
    assert codes(score) == ["amount_exact", "date_in_window", "name_all_words"]
    assert all(reason.detail for reason in score.reasons)


# --- closeness ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("invoice", "date", "days"),
    [
        (inv(), "2026-11-20", 10),  # before it
        (inv(), "2026-12-03", 3),  # after it
        (inv(due_date=None), "2026-11-04", 3),  # no due date: the issue date
    ],
)
def test_closeness(invoice, date, days):
    assert closeness_days(invoice, txn(date=day(date))) == days


# --- allocation --------------------------------------------------------------


@pytest.mark.parametrize(
    ("invoice", "transaction", "expected"),
    [
        (inv(), txn(), D("100.00")),
        (inv(), txn(amount=D("30.00")), D("30.00")),  # the transaction is smaller
        (inv(matched=D("75.00")), txn(), D("25.00")),  # the invoice is mostly paid
        (inv(), txn(amount=D("-40.00")), D("40.00")),  # abs(amount)
        (inv(), txn(allocated=D("100.00")), D("0")),
        # Allocated above a lowered amount: never below 0.
        (inv(), txn(amount=D("50.00"), allocated=D("80.00")), D("0")),
    ],
)
def test_max_allocation(invoice, transaction, expected):
    assert max_allocation(invoice, transaction) == expected


@pytest.mark.parametrize(
    ("invoice", "transaction", "amount", "expected"),
    [
        (inv(), txn(), "100.00", None),  # exactly both remainders
        (inv(), txn(), "0", "non_positive"),
        (inv(), txn(), "-5.00", "non_positive"),
        (inv(), txn(amount=D("200")), "100.01", "exceeds_invoice_remaining"),
        (inv(matched=D("60")), txn(), "40.01", "exceeds_invoice_remaining"),
        (inv(), txn(amount=D("30.00")), "30.00", None),
        (inv(), txn(amount=D("30.00")), "30.01", "exceeds_transaction_remaining"),
        (inv(), txn(allocated=D("70.00")), "30.01", "exceeds_transaction_remaining"),
        # Both exceeded: the invoice is reported first.
        (inv(), txn(amount=D("50")), "150.00", "exceeds_invoice_remaining"),
    ],
)
def test_allocation_problem(invoice, transaction, amount, expected):
    assert allocation_problem(invoice, transaction, D(amount)) == expected


# --- suggestions -------------------------------------------------------------


def test_a_good_pair_is_suggested_with_its_amount_and_closeness():
    [suggestion] = select_suggestions([inv()], [txn()], set())
    assert suggestion.invoice_id == inv().id
    assert suggestion.transaction_id == txn().id
    assert suggestion.score.points == 100
    assert suggestion.closeness == 10
    assert suggestion.amount == D("100.00")


def test_threshold_with_real_scores():
    # 60 + 7 = 67: not suggested. 60 + 10 = 70: suggested.
    some_name = txn(date=day("2020-01-01"), merchant_name="Acme", description="")
    near_date = txn(date=day("2026-12-20"), merchant_name="Other", description="")
    assert score_pair(inv(), some_name).points == 67
    assert score_pair(inv(), near_date).points == 70
    assert select_suggestions([inv()], [some_name], set()) == []
    assert len(select_suggestions([inv()], [near_date], set())) == 1


@pytest.mark.parametrize(("points", "suggested"), [(69, False), (70, True)])
def test_threshold_edge(monkeypatch, points, suggested):
    monkeypatch.setattr(engine, "score_pair", lambda i, t: Score(points, []))
    assert bool(select_suggestions([inv()], [txn()], set())) is suggested


def test_ineligible_pairs_are_never_suggested():
    assert select_suggestions([inv()], [txn(pending=True)], set()) == []


def test_decided_pairs_are_excluded():
    assert select_suggestions([inv()], [txn()], {(inv().id, txn().id)}) == []


@pytest.mark.parametrize(
    ("invoice", "transaction"),
    [
        (inv(matched=D("100.00")), txn()),  # invoice fully matched
        (inv(), txn(allocated=D("100.00"))),  # transaction fully allocated
    ],
)
def test_nothing_left_is_never_suggested(monkeypatch, invoice, transaction):
    # Even with a perfect score forced, a remainder of 0 is skipped.
    monkeypatch.setattr(engine, "score_pair", lambda i, t: Score(100, []))
    assert select_suggestions([invoice], [transaction], set()) == []


def test_recurring_same_amount_bills_pair_by_date():
    """Rent: 12 invoices and 12 payments of the same amount. With no due date
    each window spans 45 days, so a payment fits two months equally; the
    tie-break by closeness pairs each with its own month."""
    invoices, transactions, expected = [], [], set()
    for month in range(1, 13):
        invoice = inv(
            month,
            total=D("2500.00"),
            issue_date=dt.date(2026, month, 1),
            due_date=None,
            counterparty_normalized="landlord properties",
        )
        payment = txn(
            1000 + month,
            amount=D("2500.00"),
            date=dt.date(2026, month, 5),
            merchant_name="Landlord Properties",
            description="RENT",
        )
        invoices.append(invoice)
        transactions.append(payment)
        expected.add((invoice.id, payment.id))
    # Shuffled input: the result doesn't depend on order.
    result = select_suggestions(
        invoices[::-1], transactions[5:] + transactions[:5], set()
    )
    assert {(s.invoice_id, s.transaction_id) for s in result} == expected
    assert all(s.score.points == 100 and s.closeness == 4 for s in result)


def test_equal_scores_break_by_ids_whatever_the_input_order():
    twins = [inv(2), inv(1)]
    first = select_suggestions(twins, [txn()], set())
    second = select_suggestions(twins[::-1], [txn()], set())
    assert first == second
    assert [s.invoice_id for s in first] == [uuid.UUID(int=1)]


def test_results_are_sorted_best_first():
    perfect = txn(1001)
    weaker = txn(1002, amount=D("50.00"), date=day("2026-12-20"))
    weaker_invoice = inv(2, total=D("50.00"), counterparty_normalized="other")
    result = select_suggestions([weaker_invoice, inv(1)], [weaker, perfect], set())
    assert [s.score.points for s in result] == [100, 70]
    assert result == sorted(result, key=suggestion_sort_key)


def test_greedy_takes_the_best_pair_first():
    """A-T1 scores 100; A-T2 and B-T1 score 85; B-T2 is below the threshold.
    The greedy walk takes A-T1 first, which blocks both 85s, so only one
    suggestion comes out (a maximum matching would give A-T2 and B-T1).
    Documented behaviour: the best-scoring pair always wins."""
    a = inv(1)  # window 2026-11-01..2026-12-14, near until 2026-12-28
    b = inv(
        2,
        issue_date=day("2026-11-21"),
        due_date=day("2026-11-22"),  # window ..2026-12-06, near until 12-20
        counterparty_normalized="beta",
    )
    t1 = txn(1001, merchant_name="Acme Supplies Beta", description="")
    t2 = txn(1002, date=day("2026-12-24"))
    assert score_pair(a, t1).points == 100
    assert score_pair(a, t2).points == 85
    assert score_pair(b, t1).points == 85
    assert score_pair(b, t2).points == 60
    result = select_suggestions([a, b], [t1, t2], set())
    assert [(s.invoice_id, s.transaction_id) for s in result] == [(a.id, t1.id)]


# --- needs attention ---------------------------------------------------------


CONFIRMED = D("100.00")


def attention(**changes):
    return needs_attention_reasons(
        CONFIRMED, inv(), txn(allocated=CONFIRMED, **changes)
    )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, []),
        ({"removed": True}, ["transaction_removed"]),
        ({"amount": D("99.99")}, ["amount_changed"]),
        ({"currency": "USD"}, ["currency_changed"]),
        ({"currency": None}, ["currency_changed"]),
        ({"amount": D("-100.00")}, ["direction_changed"]),
        ({"amount": D("0")}, ["amount_changed", "direction_changed"]),
        ({"pending": True}, ["now_pending"]),
        # A higher amount is fine: the match still holds.
        ({"amount": D("120.00")}, []),
        # Several at once, in the fixed order.
        (
            {"removed": True, "currency": None, "amount": D("-1"), "pending": True},
            [
                "transaction_removed",
                "currency_changed",
                "direction_changed",
                "now_pending",
            ],
        ),
        # Removed: amount_changed isn't reported as well.
        ({"removed": True, "amount": D("10.00")}, ["transaction_removed"]),
    ],
)
def test_needs_attention_reasons(changes, expected):
    assert attention(**changes) == expected


def test_a_lowered_shared_transaction_flags_every_match_on_it():
    """150 allocated over two invoices (100 + 50); the bank lowers it to 120."""
    shared = txn(amount=D("120.00"), allocated=D("150.00"))
    first = needs_attention_reasons(D("100.00"), inv(1), shared)
    second = needs_attention_reasons(D("50.00"), inv(2, total=D("50.00")), shared)
    assert first == second == ["amount_changed"]
