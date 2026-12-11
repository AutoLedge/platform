"""The discrepancy routes: GET .../discrepancies, .../resolutions, and POST
.../{key}/resolve and .../{key}/reopen. The rules are proven by the detector
and store tests; these prove access, the shapes and the status codes. Every
invoice here is long past due, whatever today is."""

import datetime as dt
from decimal import Decimal

import pytest

from autoledge.models import MembershipRole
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

LONG_AGO = {"issue_date": dt.date(2025, 1, 1), "due_date": dt.date(2025, 2, 1)}


@pytest.fixture
def owner(db_session):
    return make_user(db_session, full_name="Olive Owner")


@pytest.fixture
def business(db_session, owner):
    return make_business(db_session, owner)


@pytest.fixture
def auth(owner, headers_for):
    return headers_for(owner)


@pytest.fixture
def url(business):
    return f"/businesses/{business.id}/discrepancies"


@pytest.fixture
def overdue(db_session, business):
    cp = make_counterparty(db_session, business, "Late Co")
    return make_invoice(db_session, business, cp, number="L1", **LONG_AGO)


@pytest.fixture
def short(db_session, business):
    cp = make_counterparty(db_session, business, "Short Co")
    invoice = make_invoice(db_session, business, cp, number="S1", **LONG_AGO)
    account = make_financial_account(db_session, business)
    payment = make_transaction(db_session, account, amount=Decimal("97.00"))
    make_match(db_session, invoice, payment, amount=Decimal("97.00"))
    invoice.amount_matched = Decimal("97.00")
    db_session.flush()
    return invoice


def key_of(client, url, auth, kind):
    [item] = [
        i for i in client.get(url, headers=auth).json()["items"] if i["kind"] == kind
    ]
    return item["key"]


def test_non_members_get_404(client, db_session, url, overdue, headers_for):
    outsider = headers_for(make_user(db_session, email="out@example.test"))
    assert client.get(url, headers=outsider).status_code == 404
    assert client.get(f"{url}/resolutions", headers=outsider).status_code == 404
    key = f"overdue_unpaid:{overdue.id}"
    body = {"action": "dismiss", "note": "x"}
    assert (
        client.post(f"{url}/{key}/resolve", json=body, headers=outsider).status_code
        == 404
    )
    assert client.post(f"{url}/{key}/reopen", headers=outsider).status_code == 404


def test_members_may_resolve(client, db_session, business, url, overdue, headers_for):
    member = make_user(db_session, email="member@example.test")
    add_member(db_session, business, member, MembershipRole.MEMBER)
    auth = headers_for(member)
    key = key_of(client, url, auth, "overdue_unpaid")
    response = client.post(
        f"{url}/{key}/resolve", json={"action": "paid_outside"}, headers=auth
    )
    assert response.status_code == 201


def test_list_shape(client, url, auth, overdue):
    body = client.get(url, headers=auth).json()
    assert body["total"] == 1
    assert body["by_severity"] == {"high": 1, "medium": 0, "low": 0}
    [item] = body["items"]
    assert item["kind"] == "overdue_unpaid"
    assert item["severity"] == "high"
    assert Decimal(item["amount"]) == Decimal("100.00")
    assert item["days"] > 60
    assert item["actions"] == ["paid_outside", "dismiss"]
    assert [i["invoice_number"] for i in item["invoices"]] == ["L1"]
    assert item["transactions"] == []


def test_filters_keep_the_severity_counts(client, url, auth, overdue, short):
    everything = client.get(url, headers=auth).json()
    assert everything["total"] == 2
    by_kind = client.get(url, params={"kind": "short_paid"}, headers=auth).json()
    assert [i["kind"] for i in by_kind["items"]] == ["short_paid"]
    assert by_kind["by_severity"] == everything["by_severity"]
    by_severity = client.get(url, params={"severity": "medium"}, headers=auth).json()
    assert [i["kind"] for i in by_severity["items"]] == [
        "short_paid"
    ]  # 3% short: medium
    assert client.get(url, params={"kind": "nope"}, headers=auth).status_code == 422


def test_resolve_and_the_audit_trail(client, url, auth, owner, short):
    key = key_of(client, url, auth, "short_paid")
    response = client.post(
        f"{url}/{key}/resolve",
        json={"action": "write_off", "note": "Wire fee"},
        headers=auth,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["action"] == "write_off"
    assert Decimal(body["amount"]) == Decimal("3.00")
    assert body["invoice_id"] == str(short.id)
    assert body["resolved_by_name"] == "Olive Owner"

    assert client.get(url, headers=auth).json()["total"] == 0
    [entry] = client.get(f"{url}/resolutions", headers=auth).json()["items"]
    assert entry["key"] == key and entry["note"] == "Wire fee"
    assert entry["resolved_by"] == str(owner.id)


def test_a_partial_write_off_amount(client, url, auth, short):
    key = key_of(client, url, auth, "short_paid")
    body = {"action": "write_off", "amount": "1.50"}
    response = client.post(f"{url}/{key}/resolve", json=body, headers=auth)
    assert Decimal(response.json()["amount"]) == Decimal("1.50")


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"action": "credit"}, 422),  # doesn't fit an overdue invoice
        ({"action": "dismiss"}, 422),  # no note
        ({"action": "dismiss", "note": "  "}, 422),
        ({"action": "dismiss", "note": "x", "amount": "1"}, 422),
        ({"action": "nope"}, 422),
        ({"action": "dismiss", "note": "x" * 501}, 422),
    ],
)
def test_resolve_refusals(client, url, auth, overdue, body, status):
    key = key_of(client, url, auth, "overdue_unpaid")
    assert (
        client.post(f"{url}/{key}/resolve", json=body, headers=auth).status_code
        == status
    )
    assert client.get(url, headers=auth).json()["total"] == 1


def test_unknown_and_resolved_keys_are_404(client, url, auth, overdue):
    body = {"action": "dismiss", "note": "x"}
    assert (
        client.post(
            f"{url}/overdue_unpaid:nope/resolve", json=body, headers=auth
        ).status_code
        == 404
    )
    key = key_of(client, url, auth, "overdue_unpaid")
    assert (
        client.post(f"{url}/{key}/resolve", json=body, headers=auth).status_code == 201
    )
    assert (
        client.post(f"{url}/{key}/resolve", json=body, headers=auth).status_code == 404
    )


def test_reopen(client, url, auth, overdue):
    key = key_of(client, url, auth, "overdue_unpaid")
    client.post(f"{url}/{key}/resolve", json={"action": "paid_outside"}, headers=auth)
    assert client.post(f"{url}/{key}/reopen", headers=auth).status_code == 204
    assert client.get(url, headers=auth).json()["total"] == 1
    assert client.get(f"{url}/resolutions", headers=auth).json()["items"] == []
    assert client.post(f"{url}/{key}/reopen", headers=auth).status_code == 404


def test_the_summary_counts_open_discrepancies_and_write_offs(
    client, business, url, auth, short
):
    summary_url = f"/businesses/{business.id}/reconciliation/summary"
    before = client.get(summary_url, headers=auth).json()
    assert before["open_discrepancies"] == 1
    assert before["invoices"]["partial"] == 1
    key = key_of(client, url, auth, "short_paid")
    client.post(f"{url}/{key}/resolve", json={"action": "write_off"}, headers=auth)
    after = client.get(summary_url, headers=auth).json()
    assert after["open_discrepancies"] == 0
    assert after["invoices"]["matched"] == 1
    assert after["amounts"] == []  # nothing outstanding once written off


def test_written_off_invoices_show_nothing_remaining(
    client, business, url, auth, short
):
    key = key_of(client, url, auth, "short_paid")
    client.post(f"{url}/{key}/resolve", json={"action": "write_off"}, headers=auth)
    detail = client.get(
        f"/businesses/{business.id}/invoices/{short.id}", headers=auth
    ).json()
    assert Decimal(detail["remaining"]) == 0
    assert detail["reconciliation_status"] == "matched"
