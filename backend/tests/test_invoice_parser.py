"""services/invoice_parser.py on the template fixture and workbooks derived
from it. Pure: no database, no network."""

import datetime as dt
import io
import os
import zipfile
from decimal import Decimal

import openpyxl
import pytest

from autoledge.services.invoice_parser import (
    InvoiceTemplateError,
    parse_invoice,
    validate_xlsx,
)
from tests.workbooks import (
    cells,
    clear_lines,
    rezip,
    set_cell,
    set_line,
    template_bytes,
    workbook_bytes,
)

SELLER = "Example Print & Signs Ltd."
BUYER = "Example Bakery Inc."
EXPECTED = {
    "direction": "payable",
    "invoice_number": "INV-2026-0147",
    "issue_date": dt.date(2026, 11, 15),
    "due_date": dt.date(2026, 12, 15),
    "currency": "CAD",
    "total": Decimal("860.38"),
    "counterparty_name": SELLER,
    "notes": "Thank you for your business.",
}


def fields(parsed) -> dict:
    return {name: getattr(parsed, name) for name in EXPECTED}


def codes(parsed) -> list[tuple[str, str | None, int | None]]:
    return [(w.code, w.field, w.row) for w in parsed.warnings]


def parse_with(mutate):
    return parse_invoice(workbook_bytes(mutate))


# --- the fixture -------------------------------------------------------------


def test_the_fixture_holds_the_sample_invoice():
    """The values the other tests rely on, read straight from the committed file
    (Excel's cached values included)."""
    workbook = openpyxl.load_workbook(io.BytesIO(template_bytes()), data_only=True)
    sheet = workbook["Invoice"]
    assert sheet["J1"].value == "AL-INV-1"
    assert sheet["B6"].value == "Payable"
    assert sheet["B16"].value == SELLER and sheet["B28"].value == BUYER
    assert sheet["E76"].value == 766 and sheet["E77"].value == pytest.approx(94.38)
    assert sheet["E78"].value == pytest.approx(860.38)


def test_the_template_parses_with_no_warnings():
    parsed = parse_invoice(template_bytes())
    assert fields(parsed) == EXPECTED
    assert parsed.warnings == []
    assert parsed.total.as_tuple().exponent == -2  # a 2-place Decimal, not a float


def test_a_script_made_copy_recomputes_the_total_from_the_inputs():
    data = workbook_bytes()
    check = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Invoice"]
    assert check["E78"].value is None and check["J40"].value is None  # no cache

    parsed = parse_invoice(data)
    assert fields(parsed) == EXPECTED
    assert parsed.warnings == []


def test_two_taxes_on_one_line():
    def mutate(wb):
        clear_lines(wb)
        set_line(
            wb,
            0,
            description="Consulting",
            quantity=1,
            unit_price=100.00,
            tax="GST",
            tax_rate=0.05,
            tax2="QST",
            tax_rate2=0.09975,
        )

    parsed = parse_with(mutate)
    assert parsed.total == Decimal("114.98")  # 100.00 + 5.00 + 9.98
    assert parsed.warnings == []


def test_each_line_amount_is_rounded_before_summing():
    def mutate(wb):
        clear_lines(wb)
        for index in range(3):  # 3 x (0.333 -> 0.33), tax 13% of 0.33 = 0.04
            set_line(
                wb, index, description="Item", quantity=1, unit_price=0.333,
                tax="HST", tax_rate=0.13,
            )  # fmt: skip

    assert parse_with(mutate).total == Decimal("1.11")  # not round(1.128...)


# --- the total ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed_total", "warned"),
    [(900, True), (860.40, True), (860.39, False), (860.37, False), (860.38, False)],
)
def test_cached_total_against_the_lines(typed_total, warned):
    parsed = parse_with(lambda wb: set_cell(wb, "Invoice_Total", typed_total))
    assert parsed.total == Decimal(str(typed_total)).quantize(Decimal("0.01"))
    assert (("total_mismatch", "total", None) in codes(parsed)) is warned


def test_no_total_and_no_lines_is_missing():
    def mutate(wb):
        clear_lines(wb)
        set_cell(wb, "Invoice_Total", None)

    parsed = parse_with(mutate)
    assert parsed.total is None
    assert codes(parsed) == [("required_missing", "total", None)]


@pytest.mark.parametrize("value", [0, -5])
def test_a_total_of_zero_or_less_is_warned(value):
    def mutate(wb):
        clear_lines(wb)
        set_cell(wb, "Invoice_Total", value)

    parsed = parse_with(mutate)
    assert parsed.total == Decimal(value).quantize(Decimal("0.01"))
    assert codes(parsed) == [("total_not_positive", "total", None)]


# --- direction and counterparty ----------------------------------------------


@pytest.mark.parametrize(
    ("typed", "direction", "party"),
    [
        ("Payable", "payable", SELLER),
        ("Receivable", "receivable", BUYER),
        ("  receivable ", "receivable", BUYER),
        ("PAYABLE", "payable", SELLER),
    ],
)
def test_direction_picks_the_other_party(typed, direction, party):
    parsed = parse_with(lambda wb: set_cell(wb, "Direction", typed))
    assert (parsed.direction, parsed.counterparty_name) == (direction, party)
    assert parsed.warnings == []


def test_an_unknown_direction():
    parsed = parse_with(lambda wb: set_cell(wb, "Direction", "Both"))
    assert parsed.direction is None and parsed.counterparty_name is None
    assert codes(parsed) == [("direction_invalid", "direction", None)]


# --- required fields, dates, currency ------------------------------------------


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("Direction", "direction"),
        ("Invoice_Number", "invoice_number"),
        ("Issue_Date", "issue_date"),
        ("Currency", "currency"),
        ("Seller_Name", "counterparty_name"),
    ],
)
@pytest.mark.parametrize("empty", [None, "", "   "])
def test_an_empty_required_cell(name, field, empty):
    parsed = parse_with(lambda wb: set_cell(wb, name, empty))
    assert getattr(parsed, field) is None
    assert codes(parsed) == [("required_missing", field, None)]


def test_the_buyer_is_required_for_a_receivable():
    def mutate(wb):
        set_cell(wb, "Direction", "Receivable")
        set_cell(wb, "Buyer_Name", None)

    assert codes(parse_with(mutate)) == [
        ("required_missing", "counterparty_name", None)
    ]


def test_optional_cells_may_be_empty():
    def mutate(wb):
        set_cell(wb, "Due_Date", None)
        set_cell(wb, "Notes", "   ")

    parsed = parse_with(mutate)
    assert parsed.due_date is None and parsed.notes is None
    assert parsed.warnings == []


@pytest.mark.parametrize(
    ("name", "field", "value"),
    [
        ("Issue_Date", "issue_date", "15/11/2026"),
        ("Issue_Date", "issue_date", 46341),
        ("Due_Date", "due_date", "next month"),
    ],
)
def test_a_date_that_is_not_a_date_cell(name, field, value):
    def mutate(wb):
        set_cell(wb, name, value)
        # A plain number: without this the cell's date format turns it into one.
        cells(wb, name)[0].number_format = "General"

    parsed = parse_with(mutate)
    assert getattr(parsed, field) is None
    assert codes(parsed) == [("date_invalid", field, None)]
    message = parsed.warnings[0].message
    assert "not a date" in message and "please pick the date" in message


def test_a_date_with_a_time_becomes_its_date():
    parsed = parse_with(
        lambda wb: set_cell(wb, "Issue_Date", dt.datetime(2026, 11, 15, 14, 30))
    )
    assert parsed.issue_date == dt.date(2026, 11, 15)


def test_due_before_issue_keeps_both():
    parsed = parse_with(lambda wb: set_cell(wb, "Due_Date", dt.datetime(2026, 11, 1)))
    assert parsed.issue_date == dt.date(2026, 11, 15)
    assert parsed.due_date == dt.date(2026, 11, 1)
    assert codes(parsed) == [("due_before_issue", "due_date", None)]


@pytest.mark.parametrize(("typed", "read"), [("cad", "CAD"), (" usd ", "USD")])
def test_currency_is_upper_cased(typed, read):
    parsed = parse_with(lambda wb: set_cell(wb, "Currency", typed))
    assert parsed.currency == read and parsed.warnings == []


@pytest.mark.parametrize("typed", ["CA", "C4D", "CADX", "$"])
def test_an_invalid_currency(typed):
    parsed = parse_with(lambda wb: set_cell(wb, "Currency", typed))
    assert parsed.currency is None
    assert codes(parsed) == [("currency_invalid", "currency", None)]


@pytest.mark.parametrize(
    ("typed", "read"), [(147, "147"), (147.0, "147"), (" A-1 ", "A-1")]
)
def test_invoice_number_as_text(typed, read):
    parsed = parse_with(lambda wb: set_cell(wb, "Invoice_Number", typed))
    assert parsed.invoice_number == read


def test_notes_are_trimmed():
    parsed = parse_with(lambda wb: set_cell(wb, "Notes", "  Paid by cheque.  "))
    assert parsed.notes == "Paid by cheque."


# --- line warnings -----------------------------------------------------------


@pytest.mark.parametrize("missing", ["quantity", "unit_price", "tax"])
def test_an_incomplete_line(missing):
    parsed = parse_with(lambda wb: set_line(wb, 1, **{missing: None}))
    assert ("line_incomplete", None, 41) in codes(parsed)
    assert [w.code for w in parsed.warnings].count("line_incomplete") == 1


def test_a_second_tax_without_a_rate():
    parsed = parse_with(lambda wb: set_line(wb, 0, tax2="PST"))
    assert codes(parsed) == [("tax2_missing_rate", None, 40)]


def test_lines_after_a_blank_one_are_warned_once_and_not_counted():
    def mutate(wb):
        set_line(wb, 5, description="Late item", quantity=1, unit_price=999,
                 tax="HST", tax_rate=0.13)  # fmt: skip
        set_line(wb, 7, description="Later item", quantity=1, unit_price=1,
                 tax="HST", tax_rate=0.13)  # fmt: skip

    parsed = parse_with(mutate)
    assert codes(parsed) == [("lines_after_blank", None, 45)]
    assert parsed.total == Decimal("860.38")


def test_warnings_are_plain_sentences():
    def mutate(wb):
        set_cell(wb, "Issue_Date", "soon")
        set_cell(wb, "Currency", "CA")
        set_line(wb, 0, tax2="PST")

    for warning in parse_with(mutate).warnings:
        assert warning.message[0].isupper() and warning.message.endswith(".")


# --- payment instructions ----------------------------------------------------


def test_payment_instructions_are_never_read():
    marker = "IBAN-DE89-3704-0044-0532-0130-00-MARKER"

    def mutate(wb):
        set_cell(wb, "Payment_Instructions", marker)
        set_cell(wb, "Issue_Date", "soon")  # a warning too, so messages are built

    parsed = parse_with(mutate)
    assert parsed.warnings
    assert "MARKER" not in repr(parsed)


# --- rejections --------------------------------------------------------------

NOT_XLSX = "Not a valid .xlsx file"
MACROS = "Macro-enabled workbooks aren't accepted"
LINKS = "Workbooks with links to other files aren't accepted"
LARGER = "This workbook is larger than the template allows"
VERSION = "Unknown template version '{}'; this server reads AL-INV-1"


def with_members(**kwargs) -> bytes:
    return rezip(template_bytes(), **kwargs)


def macro_content_type() -> bytes:
    types = zipfile.ZipFile(io.BytesIO(template_bytes())).read("[Content_Types].xml")
    main = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    assert main in types
    macro = b"application/vnd.ms-excel.sheet.macroEnabled.main+xml"
    return with_members(replace={"[Content_Types].xml": types.replace(main, macro)})


def cell_at(row: int, column: int) -> bytes:
    return workbook_bytes(lambda wb: wb["Invoice"].cell(row, column, value="x"))


def add_sheets(wb) -> None:
    for index in range(7):  # 4 + 7 = 11
        wb.create_sheet(f"Extra {index}")


# case -> (build the file, the 422 message)
REJECTED = {
    "random bytes": (lambda: os.urandom(4096), NOT_XLSX),
    "empty": (lambda: b"", NOT_XLSX),
    "a PDF": (lambda: b"%PDF-1.7\n" + os.urandom(512), NOT_XLSX),
    "zip without a workbook": (
        lambda: with_members(drop=("xl/workbook.xml",)),
        NOT_XLSX,
    ),
    "macro member": (
        lambda: with_members(add={"xl/vbaProject.bin": bytes(64)}),
        MACROS,
    ),
    "macro content type": (macro_content_type, MACROS),
    "external links": (
        lambda: with_members(add={"xl/externalLinks/externalLink1.xml": b"<a/>"}),
        LINKS,
    ),
    # 30 MB of zeros compresses to about 30 KB; the declared size gives it away.
    "zip bomb": (
        lambda: with_members(add={"xl/media/padding.bin": bytes(30 * 2**20)}),
        LARGER,
    ),
    "515 zip members": (
        lambda: with_members(add={f"customXml/i{i}.xml": b"<a/>" for i in range(500)}),
        LARGER,
    ),
    "11 sheets": (lambda: workbook_bytes(add_sheets), LARGER),
    "a cell in row 301": (lambda: cell_at(301, 1), LARGER),
    "a cell in column 41": (lambda: cell_at(10, 41), LARGER),
    "no Invoice sheet": (
        lambda: workbook_bytes(lambda wb: setattr(wb["Invoice"], "title", "Bill")),
        "This isn't the AutoLedge invoice template (no 'Invoice' sheet)",
    ),
    "version AL-INV-2": (
        lambda: workbook_bytes(lambda wb: set_cell(wb, "Template_Version", "AL-INV-2")),
        VERSION.format("AL-INV-2"),
    ),
    "no version": (
        lambda: workbook_bytes(lambda wb: set_cell(wb, "Template_Version", None)),
        VERSION.format(""),
    ),
}


@pytest.mark.parametrize("case", REJECTED)
def test_rejected(case):
    build, message = REJECTED[case]
    with pytest.raises(InvoiceTemplateError) as caught:
        parse_invoice(build())
    assert str(caught.value) == message


def test_the_caps_themselves_are_allowed():
    assert parse_invoice(cell_at(300, 40)).total == Decimal("860.38")


def test_validate_xlsx_accepts_any_plain_workbook():
    """The file upload takes any valid .xlsx, not only the template."""
    buffer = io.BytesIO()
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "anything"
    workbook.save(buffer)
    validate_xlsx(buffer.getvalue())
    validate_xlsx(template_bytes())
