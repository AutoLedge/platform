"""Confirm, reject and unmatch, No invoice needed, and the invoice rules with
real match rows (N21.3). Rolled back; the races are in
test_reconciliation_concurrency.py."""

import datetime as dt
import uuid
from decimal import Decimal

import pytest

from autoledge.models import ReconciliationMatch
from autoledge.services import reconciliation as engine
from autoledge.services import reconciliation_store as store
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

REMOVED = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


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
    """new_invoice(total="100.00", **make_invoice overrides), each with its own
    counterparty: 2026-11-15, due 2026-12-15, payable, CAD."""
    names = iter(range(1000))

    def build(total="100.00", **overrides):
        counterparty = make_counterparty(
            db_session, business, f"Acme Supplies {next(names)}"
        )
        return make_invoice(
            db_session, business, counterparty, total=Decimal(total), **overrides
        )

    return build


@pytest.fixture
def new_txn(db_session, account):
    """new_txn(amount="100.00", **overrides): posted, CAD, money out."""

    def build(amount="100.00", **overrides):
        return make_transaction(
            db_session, account, amount=Decimal(amount), **overrides
        )

    return build


def post_match(client, base, auth, invoice, txn, decision="confirmed", **extra):
    """invoice and txn: rows, or bare ids."""
    body = {
        "invoice_id": str(getattr(invoice, "id", invoice)),
        "transaction_id": str(getattr(txn, "id", txn)),
        "decision": decision,
    } | extra
    return client.post(f"{base}/reconciliation/matches", json=body, headers=auth)


def matched(db_session, invoice) -> tuple[Decimal, str]:
    db_session.refresh(invoice)
    return invoice.amount_matched, invoice.reconciliation_status


# --- confirm ------------------------------------------------------------------


def test_confirm_allocates_what_is_left_by_default(
    client, db_session, owner, base, auth, new_invoice, new_txn
):
    invoice, txn = new_invoice(), new_txn()
    response = post_match(client, base, auth, invoice, txn)
    assert response.status_code == 201
    data = response.json()
    assert Decimal(data.pop("amount")) == Decimal("100.00")
    assert uuid.UUID(data.pop("id"))
    assert dt.datetime.fromisoformat(data.pop("decided_at"))
    reasons = data.pop("reasons")
    assert data == {
        "invoice_id": str(invoice.id),
        "transaction_id": str(txn.id),
        "status": "confirmed",
        "source": "manual",
        "score": 92,
        "decided_by": str(owner.id),
    }
    assert [(r["code"], r["points"]) for r in reasons] == [
        ("amount_exact", 60),
        ("date_in_window", 25),
        ("name_some_words", 7),  # "ltd" isn't in the bank text
    ]
    assert all(r["detail"] for r in reasons)
    assert matched(db_session, invoice) == (Decimal("100.00"), "matched")


def test_two_transactions_pay_one_invoice(
    client, db_session, base, auth, new_invoice, new_txn
):
    invoice = new_invoice()
    first = post_match(client, base, auth, invoice, new_txn(), amount="40.00")
    assert Decimal(first.json()["amount"]) == Decimal("40.00")
    assert matched(db_session, invoice) == (Decimal("40.00"), "partial")
    # The default is now the invoice's remaining 60, not the transaction's 100.
    second = post_match(client, base, auth, invoice, new_txn())
    assert Decimal(second.json()["amount"]) == Decimal("60.00")
    assert matched(db_session, invoice) == (Decimal("100.00"), "matched")


def test_one_transaction_pays_two_invoices(
    client, db_session, base, auth, new_invoice, new_txn
):
    txn = new_txn("150.00")
    a, b = new_invoice("100.00"), new_invoice("80.00")
    assert post_match(client, base, auth, a, txn).status_code == 201
    # The default is now the transaction's remaining 50.
    response = post_match(client, base, auth, b, txn)
    assert Decimal(response.json()["amount"]) == Decimal("50.00")
    assert matched(db_session, a) == (Decimal("100.00"), "matched")
    assert matched(db_session, b) == (Decimal("50.00"), "partial")


@pytest.mark.parametrize("source", ["suggested", "manual"])
def test_the_server_scores_every_decision(
    client, db_session, base, auth, new_invoice, new_txn, source
):
    invoice, txn = new_invoice(), new_txn("250.00", date=dt.date(2027, 6, 1))
    response = post_match(client, base, auth, invoice, txn, source=source)
    data = response.json()
    assert data["source"] == source
    # A poor fit, stored as it is: only some name words.
    assert data["score"] == engine.W_NAME_SOME
    assert [r["code"] for r in data["reasons"]] == ["name_some_words"]
    # The client can't send its own.
    sent = post_match(client, base, auth, invoice, new_txn(), score=100)
    assert sent.status_code == 422


# --- refusals -----------------------------------------------------------------


@pytest.mark.parametrize("unknown", ["invoice", "transaction"])
def test_unknown_or_another_business_pair_is_404(
    client, db_session, base, auth, new_invoice, new_txn, unknown
):
    stranger = make_user(db_session)
    other = make_business(db_session, stranger)
    other_invoice = make_invoice(
        db_session, other, make_counterparty(db_session, other)
    )
    other_txn = make_transaction(db_session, make_financial_account(db_session, other))
    invoice, txn = new_invoice(), new_txn()

    foreign = other_invoice if unknown == "invoice" else other_txn
    for foreign_id in (uuid.uuid4(), foreign.id):
        pair = (foreign_id, txn) if unknown == "invoice" else (invoice, foreign_id)
        response = post_match(client, base, auth, *pair)
        assert response.status_code == 404
        assert response.json() == {"detail": f"{unknown.capitalize()} not found"}


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"pending": True}, "pending"),
        ({"removed_at": REMOVED}, "removed"),
        ({"currency": None}, "no_currency"),
        ({"currency": "USD"}, "currency_mismatch"),
        ({"amount": Decimal("-100.00")}, "direction_mismatch"),
    ],
)
def test_an_ineligible_pair_is_422(
    client, base, auth, new_invoice, new_txn, overrides, problem
):
    response = post_match(client, base, auth, new_invoice(), new_txn(**overrides))
    assert response.status_code == 422
    assert response.json() == {"detail": store.ELIGIBILITY_MESSAGES[problem]}


@pytest.mark.parametrize(
    ("decision", "amount", "detail"),
    [
        ("confirmed", "0", "The amount must be above 0"),
        ("confirmed", "-5.00", "The amount must be above 0"),
        ("confirmed", "10.001", None),  # schema: at most 2 decimal places
        ("rejected", "10.00", "A rejection has no amount"),
    ],
)
def test_a_bad_amount_is_422(
    client, db_session, base, auth, new_invoice, new_txn, decision, amount, detail
):
    invoice = new_invoice()
    response = post_match(
        client, base, auth, invoice, new_txn(), decision, amount=amount
    )
    assert response.status_code == 422
    if detail:
        assert response.json() == {"detail": detail}
    assert matched(db_session, invoice) == (Decimal("0"), "unmatched")


def test_a_marked_transaction_cannot_be_matched(
    client, db_session, owner, base, auth, new_invoice, new_txn
):
    txn = new_txn(no_invoice_marked_at=REMOVED, no_invoice_marked_by=owner.id)
    for decision in ("confirmed", "rejected"):
        response = post_match(client, base, auth, new_invoice(), txn, decision)
        assert response.status_code == 409
        assert response.json() == {"detail": store.MARKED_MESSAGE}


@pytest.mark.parametrize("first", ["confirmed", "rejected"])
def test_a_pair_is_decided_once(client, base, auth, new_invoice, new_txn, first):
    invoice, txn = new_invoice(), new_txn()
    post_match(client, base, auth, invoice, txn, first, amount=None)
    for decision in ("confirmed", "rejected"):
        response = post_match(client, base, auth, invoice, txn, decision)
        assert response.status_code == 409
        assert response.json() == {"detail": "This pair already has a decision"}


def test_amounts_above_what_is_left_are_409(client, base, auth, new_invoice, new_txn):
    invoice = new_invoice()
    post_match(client, base, auth, invoice, new_txn(), amount="70.00")
    over_invoice = post_match(client, base, auth, invoice, new_txn(), amount="30.01")
    assert over_invoice.status_code == 409
    assert over_invoice.json() == {
        "detail": "The amount is more than what is left on the invoice (30.00 CAD)"
    }

    txn = new_txn("20.00")
    over_txn = post_match(client, base, auth, new_invoice(), txn, amount="20.01")
    assert over_txn.status_code == 409
    assert over_txn.json() == {
        "detail": "The amount is more than what is left of the transaction (20.00 CAD)"
    }
    # With nothing left, the default amount names the side that is used up.
    post_match(client, base, auth, new_invoice(), txn)  # txn: 20 of 20 used
    used_up = post_match(client, base, auth, new_invoice(), txn)
    assert used_up.status_code == 409
    assert used_up.json() == {"detail": "Nothing is left to match on the transaction"}
    full = new_invoice()
    post_match(client, base, auth, full, new_txn())  # invoice: 100 of 100 matched
    used_up = post_match(client, base, auth, full, new_txn())
    assert used_up.status_code == 409
    assert used_up.json() == {"detail": "Nothing is left to match on the invoice"}


ENDPOINTS = [
    ("post", "/reconciliation/matches"),
    ("delete", "/reconciliation/matches/{id}"),
    ("post", "/transactions/{id}/no-invoice"),
    ("delete", "/transactions/{id}/no-invoice"),
]


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_access(client, db_session, base, headers_for, method, path):
    url = base + path.format(id=uuid.uuid4())
    kwargs = {"json": {}} if method == "post" and "matches" in path else {}
    assert client.request(method, url, **kwargs).status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    response = client.request(method, url, headers=headers_for(stranger), **kwargs)
    assert response.status_code == 404
    assert response.json() == {"detail": "Business not found"}


def test_any_member_decides(
    client, db_session, business, base, headers_for, new_invoice, new_txn
):
    member = make_user(db_session)
    add_member(db_session, business, member)
    response = post_match(client, base, headers_for(member), new_invoice(), new_txn())
    assert response.status_code == 201
    assert response.json()["decided_by"] == str(member.id)


# --- reject and unmatch -------------------------------------------------------


def test_reject_then_unmatch_then_confirm(
    client, db_session, base, auth, new_invoice, new_txn
):
    invoice, txn = new_invoice(), new_txn()
    rejected = post_match(client, base, auth, invoice, txn, "rejected")
    assert rejected.status_code == 201
    assert rejected.json()["amount"] is None
    assert rejected.json()["status"] == "rejected"
    assert matched(db_session, invoice) == (Decimal("0"), "unmatched")

    url = f"{base}/reconciliation/matches/{rejected.json()['id']}"
    assert client.delete(url, headers=auth).status_code == 204
    assert post_match(client, base, auth, invoice, txn).status_code == 201


def test_unmatch_recomputes_amount_matched(
    client, db_session, base, auth, new_invoice, new_txn
):
    invoice = new_invoice()
    first = post_match(client, base, auth, invoice, new_txn(), amount="40.00")
    post_match(client, base, auth, invoice, new_txn(), amount="60.00")
    url = f"{base}/reconciliation/matches/{first.json()['id']}"

    assert client.delete(url, headers=auth).status_code == 204
    assert matched(db_session, invoice) == (Decimal("60.00"), "partial")
    assert client.delete(url, headers=auth).status_code == 404


def test_unmatch_works_for_a_removed_transaction(
    client, db_session, base, auth, new_invoice, new_txn
):
    invoice, txn = new_invoice(), new_txn()
    match_id = post_match(client, base, auth, invoice, txn).json()["id"]
    txn.removed_at = REMOVED
    db_session.flush()
    url = f"{base}/reconciliation/matches/{match_id}"
    assert client.delete(url, headers=auth).status_code == 204
    assert matched(db_session, invoice) == (Decimal("0"), "unmatched")


def test_another_business_match_is_404(client, db_session, base, auth):
    stranger = make_user(db_session)
    other = make_business(db_session, stranger)
    match = make_match(
        db_session,
        make_invoice(db_session, other, make_counterparty(db_session, other)),
        make_transaction(db_session, make_financial_account(db_session, other)),
    )
    url = f"{base}/reconciliation/matches/{match.id}"
    response = client.delete(url, headers=auth)
    assert response.status_code == 404
    assert response.json() == {"detail": "Match not found"}
    assert db_session.get(ReconciliationMatch, match.id) is not None


def test_amount_matched_is_recomputed_not_incremented(
    client, db_session, base, auth, new_invoice, new_txn
):
    invoice = new_invoice()
    post_match(client, base, auth, invoice, new_txn(), amount="30.00")
    invoice.amount_matched = Decimal("0")  # wrong on purpose
    db_session.flush()
    post_match(client, base, auth, invoice, new_txn(), amount="20.00")
    assert matched(db_session, invoice) == (Decimal("50.00"), "partial")


# --- the invoice rules, with real match rows ----------------------------------


def test_a_confirmed_match_locks_the_invoice(
    client, db_session, base, auth, new_invoice, new_txn, fake_storage
):
    invoice = new_invoice()
    post_match(client, base, auth, invoice, new_txn(), amount="40.00")
    url = f"{base}/invoices/{invoice.id}"

    def patch(**changes):
        return client.patch(url, json=changes, headers=auth).status_code

    assert patch(total="39.99") == 409
    assert patch(direction="receivable") == 409
    assert patch(currency="USD") == 409
    assert patch(direction="payable", currency="CAD", total="40.00") == 200
    assert client.delete(url, headers=auth).status_code == 409


def test_a_rejected_match_locks_nothing(
    client, db_session, base, auth, new_invoice, new_txn, fake_storage
):
    invoice = new_invoice()
    match_id = post_match(client, base, auth, invoice, new_txn(), "rejected").json()[
        "id"
    ]
    url = f"{base}/invoices/{invoice.id}"
    changes = {"total": "1.00", "direction": "receivable", "currency": "USD"}
    assert client.patch(url, json=changes, headers=auth).status_code == 200
    assert client.delete(url, headers=auth).status_code == 204
    assert db_session.get(ReconciliationMatch, uuid.UUID(match_id)) is None


# --- No invoice needed --------------------------------------------------------


def test_mark_and_unmark_are_idempotent(client, db_session, owner, base, auth, new_txn):
    txn = new_txn()
    url = f"{base}/transactions/{txn.id}/no-invoice"

    response = client.post(url, headers=auth)
    assert response.status_code == 200
    assert response.json()["id"] == str(txn.id)
    db_session.refresh(txn)
    marked_at = txn.no_invoice_marked_at
    assert marked_at is not None
    assert txn.no_invoice_marked_by == owner.id

    assert client.post(url, headers=auth).status_code == 200
    db_session.refresh(txn)
    assert txn.no_invoice_marked_at == marked_at  # unchanged

    for _ in range(2):
        assert client.delete(url, headers=auth).status_code == 200
        db_session.refresh(txn)
        assert (txn.no_invoice_marked_at, txn.no_invoice_marked_by) == (None, None)


def test_mark_refusals(client, db_session, base, auth, new_invoice, new_txn):
    def mark(txn_id):
        return client.post(f"{base}/transactions/{txn_id}/no-invoice", headers=auth)

    pending = mark(new_txn(pending=True).id)
    assert pending.status_code == 422
    assert pending.json() == {"detail": "A pending transaction can't be marked"}

    txn = new_txn()
    post_match(client, base, auth, new_invoice(), txn, amount="10.00")
    conflict = mark(txn.id)
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "Unmatch this transaction before marking it"}

    stranger = make_user(db_session)
    other = make_business(db_session, stranger)
    foreign = make_transaction(db_session, make_financial_account(db_session, other))
    for txn_id in (uuid.uuid4(), foreign.id, new_txn(removed_at=REMOVED).id):
        assert mark(txn_id).status_code == 404
        url = f"{base}/transactions/{txn_id}/no-invoice"
        assert client.delete(url, headers=auth).status_code == 404


def test_a_rejected_match_does_not_stop_marking(
    client, base, auth, new_invoice, new_txn
):
    txn = new_txn()
    post_match(client, base, auth, new_invoice(), txn, "rejected")
    url = f"{base}/transactions/{txn.id}/no-invoice"
    assert client.post(url, headers=auth).status_code == 200
