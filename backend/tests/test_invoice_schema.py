"""Invoice tables (N19): the rules the database itself enforces."""

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from autoledge.models import (
    Counterparty,
    Invoice,
    InvoiceDirection,
    InvoiceFile,
    ReconciliationStatus,
)
from tests.factories import (
    make_business,
    make_counterparty,
    make_invoice,
    make_invoice_file,
    make_user,
)

INVOICE_TABLES = ("counterparties", "invoices", "invoice_files")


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
    owner = make_user(db_session)
    business = make_business(db_session, owner)
    return owner, business, make_counterparty(db_session, business)


# --- tables ------------------------------------------------------------------


@pytest.mark.parametrize("table", INVOICE_TABLES)
def test_table_exists_with_rls_and_no_policies(db_session, table):
    rls = db_session.scalar(
        text(
            "select rowsecurity from pg_tables "
            "where schemaname = 'public' and tablename = :t"
        ),
        {"t": table},
    )
    assert rls is True
    policies = db_session.scalar(
        text(
            "select count(*) from pg_policies "
            "where schemaname = 'public' and tablename = :t"
        ),
        {"t": table},
    )
    assert policies == 0


# --- counterparties ----------------------------------------------------------


def test_same_normalized_name_twice_in_a_business_is_rejected(db_session, setup):
    _, business, _ = setup
    assert_rejected(
        db_session,
        "counterparties_business_id_normalized_name_key",
        lambda: make_counterparty(db_session, business, name=" ACME Supplies Ltd "),
    )


def test_same_normalized_name_in_another_business_is_fine(db_session, setup):
    owner, _, _ = setup
    other = make_business(db_session, owner, name="Other Co")
    make_counterparty(db_session, other)  # no error


@pytest.mark.parametrize(
    ("field", "constraint"),
    [
        ("name", "counterparties_name_not_blank_check"),
        ("normalized_name", "counterparties_normalized_name_not_blank_check"),
    ],
)
@pytest.mark.parametrize("blank", ["", "  "])
def test_blank_counterparty_names_are_rejected(
    db_session, setup, field, constraint, blank
):
    _, business, _ = setup
    values = {"name": "Blank Test", "normalized_name": "blank test", field: blank}

    def add():
        db_session.add(Counterparty(business_id=business.id, **values))

    assert_rejected(db_session, constraint, add)


# --- invoices: status and defaults -------------------------------------------


def test_new_invoice_defaults(db_session, setup):
    _, business, counterparty = setup
    invoice = make_invoice(db_session, business, counterparty)
    # eager_defaults: the server values are loaded by the INSERT itself.
    assert invoice.amount_matched == Decimal("0")
    assert invoice.reconciliation_status == ReconciliationStatus.UNMATCHED
    assert invoice.created_at is not None
    assert invoice.updated_at is not None


def test_status_is_computed_from_the_amounts(db_session, setup):
    _, business, counterparty = setup
    invoice = make_invoice(db_session, business, counterparty, total=Decimal("100.00"))
    assert invoice.reconciliation_status == "unmatched"
    # No refresh needed: eager_defaults fetches the generated column on UPDATE.
    invoice.amount_matched = Decimal("40.00")
    db_session.flush()
    assert invoice.reconciliation_status == "partial"
    invoice.amount_matched = Decimal("100.00")
    db_session.flush()
    assert invoice.reconciliation_status == "matched"
    invoice.amount_matched = Decimal("0")
    db_session.flush()
    db_session.refresh(invoice)
    assert invoice.reconciliation_status == "unmatched"


# --- invoices: accepted ------------------------------------------------------


def test_due_date_equal_to_issue_date_is_fine(db_session, setup):
    _, business, counterparty = setup
    day = dt.date(2026, 11, 15)
    make_invoice(db_session, business, counterparty, issue_date=day, due_date=day)


def test_no_due_date_is_fine(db_session, setup):
    _, business, counterparty = setup
    make_invoice(db_session, business, counterparty, due_date=None)


def test_same_number_for_another_counterparty_is_fine(db_session, setup):
    _, business, counterparty = setup
    second = make_counterparty(db_session, business, name="Beta Services")
    make_invoice(db_session, business, counterparty, number="INV-7")
    make_invoice(db_session, business, second, number="INV-7")


def test_same_number_in_the_other_direction_is_fine(db_session, setup):
    _, business, counterparty = setup
    make_invoice(db_session, business, counterparty, direction=InvoiceDirection.PAYABLE)
    make_invoice(
        db_session, business, counterparty, direction=InvoiceDirection.RECEIVABLE
    )


# --- invoices: rejected ------------------------------------------------------


def test_the_same_invoice_twice_is_rejected(db_session, setup):
    _, business, counterparty = setup
    make_invoice(db_session, business, counterparty, number="INV-9")
    assert_rejected(
        db_session,
        "invoices_business_counterparty_direction_number_key",
        lambda: make_invoice(db_session, business, counterparty, number="INV-9"),
    )


@pytest.mark.parametrize("number", ["", "   "])
def test_blank_invoice_number_is_rejected(db_session, setup, number):
    _, business, counterparty = setup
    assert_rejected(
        db_session,
        "invoices_invoice_number_not_blank_check",
        lambda: make_invoice(db_session, business, counterparty, number=number),
    )


def test_due_date_before_issue_date_is_rejected(db_session, setup):
    _, business, counterparty = setup
    assert_rejected(
        db_session,
        "invoices_dates_check",
        lambda: make_invoice(
            db_session,
            business,
            counterparty,
            issue_date=dt.date(2026, 11, 15),
            due_date=dt.date(2026, 11, 14),
        ),
    )


@pytest.mark.parametrize("currency", ["cad", "CA", "CADX", "C4D"])
def test_invalid_currency_is_rejected(db_session, setup, currency):
    _, business, counterparty = setup
    assert_rejected(
        db_session,
        "invoices_currency_check",
        lambda: make_invoice(db_session, business, counterparty, currency=currency),
    )


def test_unknown_direction_is_rejected(db_session, setup):
    # Raw SQL: the ORM's Enum type would refuse 'sideways' before the database.
    _, business, counterparty = setup

    def insert():
        db_session.execute(
            text(
                "insert into invoices (business_id, counterparty_id, direction, "
                "invoice_number, issue_date, currency, total) "
                "values (:b, :c, 'sideways', 'INV-1', '2026-11-15', 'CAD', 100)"
            ),
            {"b": business.id, "c": counterparty.id},
        )

    assert_rejected(db_session, "invoices_direction_check", insert)


def test_zero_total_is_rejected(db_session, setup):
    _, business, counterparty = setup
    assert_rejected(
        db_session,
        "invoices_total_positive_check",
        lambda: make_invoice(db_session, business, counterparty, total=Decimal("0")),
    )


def test_negative_total_is_rejected(db_session, setup):
    # A negative total also breaks amount_matched <= total (amount_matched is
    # 0), and Postgres reports whichever CHECK it evaluates first.
    _, business, counterparty = setup
    assert_rejected(
        db_session,
        ("invoices_total_positive_check", "invoices_amount_matched_range_check"),
        lambda: make_invoice(
            db_session, business, counterparty, total=Decimal("-1.00")
        ),
    )


def test_negative_amount_matched_is_rejected(db_session, setup):
    _, business, counterparty = setup
    assert_rejected(
        db_session,
        "invoices_amount_matched_range_check",
        lambda: make_invoice(
            db_session, business, counterparty, amount_matched=Decimal("-0.01")
        ),
    )


def test_cannot_match_more_than_the_total(db_session, setup):
    _, business, counterparty = setup
    invoice = make_invoice(db_session, business, counterparty, total=Decimal("100.00"))

    def overpay():
        invoice.amount_matched = Decimal("100.01")

    assert_rejected(db_session, "invoices_amount_matched_range_check", overpay)


# --- invoices: relationships -------------------------------------------------


def test_invoice_for_another_businesses_counterparty_is_rejected(db_session, setup):
    owner, _, counterparty = setup
    other = make_business(db_session, owner, name="Other Co")
    assert_rejected(
        db_session,
        "invoices_counterparty_id_business_id_fkey",
        lambda: make_invoice(db_session, other, counterparty),
    )


def test_a_counterparty_with_invoices_cannot_be_deleted(db_session, setup):
    _, business, counterparty = setup
    make_invoice(db_session, business, counterparty)
    assert_rejected(
        db_session,
        "invoices_counterparty_id_business_id_fkey",
        lambda: db_session.execute(
            delete(Counterparty).where(Counterparty.id == counterparty.id)
        ),
    )


def test_deleting_the_creating_user_keeps_the_invoice(db_session, setup):
    _, business, counterparty = setup
    creator = make_user(db_session)
    invoice = make_invoice(db_session, business, counterparty, created_by=creator)
    db_session.execute(
        text("delete from auth.users where id = :id"), {"id": creator.id}
    )
    db_session.refresh(invoice)
    assert invoice.created_by is None


# --- invoice_files -----------------------------------------------------------


def test_deleting_an_invoice_removes_its_file_row(db_session, setup):
    _, business, counterparty = setup
    invoice = make_invoice(db_session, business, counterparty)
    make_invoice_file(db_session, invoice)
    db_session.execute(delete(Invoice).where(Invoice.id == invoice.id))
    found = db_session.scalar(
        select(InvoiceFile.id).where(InvoiceFile.invoice_id == invoice.id)
    )
    assert found is None


def test_second_file_for_the_same_invoice_is_rejected(db_session, setup):
    _, business, counterparty = setup
    invoice = make_invoice(db_session, business, counterparty)
    make_invoice_file(db_session, invoice)
    assert_rejected(
        db_session,
        "invoice_files_invoice_id_key",
        lambda: make_invoice_file(db_session, invoice),
    )


def test_file_in_another_business_than_its_invoice_is_rejected(db_session, setup):
    owner, business, counterparty = setup
    other = make_business(db_session, owner, name="Other Co")
    invoice = make_invoice(db_session, business, counterparty)

    def add():
        db_session.add(
            InvoiceFile(
                business_id=other.id,
                invoice_id=invoice.id,
                storage_path=f"{other.id}/{invoice.id}/x",
                original_filename="invoice.xlsx",
                content_type="application/pdf",
                size_bytes=10,
                sha256="b" * 64,
            )
        )

    assert_rejected(db_session, "invoice_files_invoice_id_business_id_fkey", add)


def test_duplicate_storage_path_is_rejected(db_session, setup):
    _, business, counterparty = setup
    first = make_invoice(db_session, business, counterparty, number="INV-1")
    second = make_invoice(db_session, business, counterparty, number="INV-2")
    make_invoice_file(db_session, first, path="same/path")
    assert_rejected(
        db_session,
        "invoice_files_storage_path_key",
        lambda: make_invoice_file(db_session, second, path="same/path"),
    )


def test_zero_size_is_rejected(db_session, setup):
    _, business, counterparty = setup
    invoice = make_invoice(db_session, business, counterparty)
    assert_rejected(
        db_session,
        "invoice_files_size_bytes_positive_check",
        lambda: make_invoice_file(db_session, invoice, size_bytes=0),
    )


@pytest.mark.parametrize(
    "sha256", ["A" * 64, "a" * 63, "a" * 65, "g" * 64, "", "a" * 62 + " a"]
)
def test_sha256_must_be_64_lowercase_hex(db_session, setup, sha256):
    _, business, counterparty = setup
    invoice = make_invoice(db_session, business, counterparty)
    assert_rejected(
        db_session,
        "invoice_files_sha256_hex_check",
        lambda: make_invoice_file(db_session, invoice, sha256=sha256),
    )


def test_deleting_the_uploader_keeps_the_file(db_session, setup):
    _, business, counterparty = setup
    uploader = make_user(db_session)
    invoice = make_invoice(db_session, business, counterparty)
    invoice_file = make_invoice_file(db_session, invoice, uploaded_by=uploader)
    db_session.execute(
        text("delete from auth.users where id = :id"), {"id": uploader.id}
    )
    db_session.refresh(invoice_file)
    assert invoice_file.uploaded_by is None
