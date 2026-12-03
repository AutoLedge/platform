"""POST /businesses/{business_id}/invoices/parse on the real app."""

import os

import pytest
from sqlalchemy import text

from tests.factories import add_member, make_business, make_user
from tests.workbooks import XLSX, set_cell, template_bytes, workbook_bytes

MB5 = 5 * 1024 * 1024


@pytest.fixture
def owner(db_session):
    return make_user(db_session)


@pytest.fixture
def business(db_session, owner):
    return make_business(db_session, owner)


def post(client, business, data, headers, name="invoice.xlsx", content_type=XLSX):
    return client.post(
        f"/businesses/{business.id}/invoices/parse",
        files={"file": (name, data, content_type)},
        headers=headers,
    )


def counts(db_session) -> dict[str, int]:
    """Every place the parse endpoint must not write to."""
    tables = ("invoices", "counterparties", "invoice_files", "storage.objects")
    return {
        table: db_session.execute(text(f"select count(*) from {table}")).scalar_one()
        for table in tables
    }


def test_returns_the_fields(client, business, owner, headers_for):
    response = post(client, business, template_bytes(), headers_for(owner))
    assert response.status_code == 200
    assert response.json() == {
        "template_version": "AL-INV-1",
        "fields": {
            "direction": "payable",
            "invoice_number": "INV-2026-0147",
            "issue_date": "2026-11-15",
            "due_date": "2026-12-15",
            "currency": "CAD",
            "total": "860.38",
            "counterparty_name": "Example Print & Signs Ltd.",
            "notes": "Thank you for your business.",
        },
        "warnings": [],
    }


def test_returns_warnings(client, business, owner, headers_for):
    def mutate(wb):
        set_cell(wb, "Currency", "CA")
        set_cell(wb, "Invoice_Number", None)

    response = post(client, business, workbook_bytes(mutate), headers_for(owner))
    assert response.status_code == 200
    body = response.json()
    assert body["fields"]["currency"] is None
    assert body["fields"]["invoice_number"] is None
    assert [(w["code"], w["field"], w["row"]) for w in body["warnings"]] == [
        ("required_missing", "invoice_number", None),
        ("currency_invalid", "currency", None),
    ]
    assert all(w["message"] for w in body["warnings"])


def test_writes_nothing(client, db_session, business, owner, headers_for):
    before = counts(db_session)
    response = post(client, business, template_bytes(), headers_for(owner))
    assert response.status_code == 200
    assert counts(db_session) == before


def test_a_member_may_parse(client, db_session, business, headers_for):
    member = make_user(db_session)
    add_member(db_session, business, member)
    response = post(client, business, template_bytes(), headers_for(member))
    assert response.status_code == 200


def test_a_non_member_gets_404(client, db_session, business, headers_for):
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    response = post(client, business, template_bytes(), headers_for(stranger))
    assert response.status_code == 404


def test_no_token_is_401(client, business):
    assert post(client, business, template_bytes(), {}).status_code == 401


def test_over_5_mb_is_413(client, business, owner, headers_for):
    response = post(client, business, b"\0" * (MB5 + 1), headers_for(owner))
    assert response.status_code == 413
    assert response.json() == {"detail": "File is larger than 5 MB"}


def test_exactly_5_mb_is_read(client, business, owner, headers_for):
    response = post(client, business, b"\0" * MB5, headers_for(owner))
    assert response.status_code == 422  # read, then refused as not a workbook


def test_not_a_workbook_is_422(client, business, owner, headers_for):
    response = post(client, business, os.urandom(2048), headers_for(owner))
    assert response.status_code == 422
    assert response.json() == {"detail": "Not a valid .xlsx file"}


def test_a_wrong_template_version_is_422(client, business, owner, headers_for):
    data = workbook_bytes(lambda wb: set_cell(wb, "Template_Version", "AL-INV-2"))
    response = post(client, business, data, headers_for(owner))
    assert response.status_code == 422
    assert response.json() == {
        "detail": "Unknown template version 'AL-INV-2'; this server reads AL-INV-1"
    }


def test_no_file_is_422(client, business, owner, headers_for):
    response = client.post(
        f"/businesses/{business.id}/invoices/parse", headers=headers_for(owner)
    )
    assert response.status_code == 422


def test_the_client_content_type_and_name_do_not_matter(
    client, business, owner, headers_for
):
    data, headers = template_bytes(), headers_for(owner)
    response = post(
        client, business, data, headers, "../../scan.pdf", "application/pdf"
    )
    assert response.status_code == 200
