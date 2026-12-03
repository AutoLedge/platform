"""Reads one invoice from an AutoLedge Invoice Template v1 workbook (AL-INV-1).

Pure: no database, no network, and no logging of cell values. The contract is
the template's cell map: cells are read by defined name, never by address, and
with cached values only (data_only), never formulas.

    validate_xlsx(data)   container checks shared with the file upload: a real
                          .xlsx, no macros, no external links, size caps
    parse_invoice(data)   the fields of the invoice, with warnings for
                          everything a person can fix before saving

A file that isn't a usable template raises InvoiceTemplateError (the routes
answer 422 with its message). Everything else becomes a ParseWarning.

The template's payment-instructions cell (it may hold bank details) is never
read.
"""

import datetime as dt
import io
import posixpath
import re
import warnings
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from xml.etree import ElementTree

import openpyxl
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string

TEMPLATE_VERSION = "AL-INV-1"
INVOICE_SHEET = "Invoice"

# Container caps, checked from the zip directory before anything is extracted.
MAX_ZIP_MEMBERS = 500
MAX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024
MAX_SHEETS = 10
MAX_INVOICE_ROWS = 300
MAX_INVOICE_COLUMNS = 40

NOT_XLSX = "Not a valid .xlsx file"
MACROS = "Macro-enabled workbooks aren't accepted"
EXTERNAL_LINKS = "Workbooks with links to other files aren't accepted"
TOO_LARGE = "This workbook is larger than the template allows"
NOT_TEMPLATE = "This isn't the AutoLedge invoice template (no 'Invoice' sheet)"

_SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"

CENT = Decimal("0.01")
# The Line_* names the total fallback and the line warnings read.
LINE_COLUMNS = (
    "Quantity", "UnitPrice", "DiscountPct", "Tax", "TaxRate", "Tax2", "TaxRate2",
    "Net", "TaxAmount", "TaxAmount2",
)  # fmt: skip
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


class InvoiceTemplateError(Exception):
    """The file isn't a usable template. str(error) is safe to show the user."""


@dataclass(frozen=True)
class ParseWarning:
    code: str
    message: str
    field: str | None = None  # response field name, or None
    row: int | None = None  # worksheet row, for line warnings


@dataclass(frozen=True)
class ParsedInvoice:
    direction: str | None  # "payable" | "receivable"
    invoice_number: str | None
    issue_date: dt.date | None
    due_date: dt.date | None
    currency: str | None
    total: Decimal | None
    counterparty_name: str | None
    notes: str | None
    warnings: list[ParseWarning] = field(default_factory=list)


# --- container checks --------------------------------------------------------


def validate_xlsx(data: bytes) -> None:
    """Reject anything that isn't a plain, reasonably sized .xlsx workbook.

    Reads the zip directory and three small XML parts only; no worksheet is
    loaded unless it is the Invoice sheet, which is streamed for its size.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile, ValueError, OSError:
        raise InvoiceTemplateError(NOT_XLSX) from None

    with archive:
        members = archive.infolist()
        # Sizes first: the declared sizes bound what zipfile will ever extract.
        total_size = sum(member.file_size for member in members)
        if len(members) > MAX_ZIP_MEMBERS or total_size > MAX_UNCOMPRESSED_BYTES:
            raise InvoiceTemplateError(TOO_LARGE)

        names = {member.filename for member in members}
        lowered = {name.lower() for name in names}
        if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
            raise InvoiceTemplateError(NOT_XLSX)
        if any(name.endswith("vbaproject.bin") for name in lowered):
            raise InvoiceTemplateError(MACROS)
        if any(name.startswith("xl/externallinks/") for name in lowered):
            raise InvoiceTemplateError(EXTERNAL_LINKS)

        try:
            content_types = archive.read("[Content_Types].xml").lower()
            if b"macroenabled" in content_types or b"vbaproject" in content_types:
                raise InvoiceTemplateError(MACROS)
            if b"externallink" in content_types:
                raise InvoiceTemplateError(EXTERNAL_LINKS)
            sheets = _sheet_parts(archive)
            if len(sheets) > MAX_SHEETS:
                raise InvoiceTemplateError(TOO_LARGE)
            invoice_part = sheets.get(INVOICE_SHEET)
            if invoice_part is not None:
                if invoice_part not in names:
                    raise InvoiceTemplateError(NOT_XLSX)
                _check_sheet_size(archive, invoice_part)
        except InvoiceTemplateError:
            raise
        except KeyError, ElementTree.ParseError, zipfile.BadZipFile, OSError:
            raise InvoiceTemplateError(NOT_XLSX) from None


def _sheet_parts(archive: zipfile.ZipFile) -> dict[str, str]:
    """Sheet name -> zip member of its worksheet XML."""
    workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    targets = {}
    if "xl/_rels/workbook.xml.rels" in archive.namelist():
        rels = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        for rel in rels.iter(f"{_PKG_REL_NS}Relationship"):
            target = rel.get("Target", "")
            if target.startswith("/"):
                path = target.lstrip("/")
            else:
                path = posixpath.normpath(posixpath.join("xl", target))
            targets[rel.get("Id")] = path
    parts = {}
    for sheet in workbook.iter(f"{_SHEET_NS}sheet"):
        parts[sheet.get("name", "")] = targets.get(sheet.get(f"{_REL_NS}id"), "")
    return parts


def _check_sheet_size(archive: zipfile.ZipFile, part: str) -> None:
    """Stream the sheet XML and stop at the first cell beyond the caps."""
    with archive.open(part) as stream:
        for _, element in ElementTree.iterparse(stream, events=("start",)):
            if element.tag == f"{_SHEET_NS}row":
                row = element.get("r")
                if row is not None and row.isdigit() and int(row) > MAX_INVOICE_ROWS:
                    raise InvoiceTemplateError(TOO_LARGE)
            elif element.tag == f"{_SHEET_NS}c":
                ref = element.get("r")
                if ref:
                    try:
                        letters, row = coordinate_from_string(ref)
                        column = column_index_from_string(letters)
                    except ValueError:
                        raise InvoiceTemplateError(NOT_XLSX) from None
                    if row > MAX_INVOICE_ROWS or column > MAX_INVOICE_COLUMNS:
                        raise InvoiceTemplateError(TOO_LARGE)


# --- parsing -----------------------------------------------------------------

FIELD_LABELS = {
    "direction": "Direction",
    "invoice_number": "Invoice number",
    "issue_date": "Issue date",
    "due_date": "Due date",
    "currency": "Currency",
}


def parse_invoice(data: bytes) -> ParsedInvoice:
    """The invoice in a template v1 workbook, and what a person should check."""
    validate_xlsx(data)
    try:
        with warnings.catch_warnings():
            # openpyxl warns about workbook features it drops (data validation
            # extensions and the like); none of them matter here.
            warnings.simplefilter("ignore")
            workbook = openpyxl.load_workbook(
                io.BytesIO(data), data_only=True, keep_links=False
            )
    except Exception:  # openpyxl raises many types for a malformed workbook
        raise InvoiceTemplateError(NOT_XLSX) from None

    try:
        if INVOICE_SHEET not in workbook.sheetnames:
            raise InvoiceTemplateError(NOT_TEMPLATE)
        return _Reader(workbook).parse()
    finally:
        workbook.close()


class _Reader:
    def __init__(self, workbook) -> None:
        self.workbook = workbook
        self.warnings: list[ParseWarning] = []

    def warn(self, code: str, message: str, *, field=None, row=None) -> None:
        self.warnings.append(ParseWarning(code, message, field=field, row=row))

    # Defined names -----------------------------------------------------------

    def cells(self, name: str, *, required: bool = True) -> list[Any]:
        """The cells a workbook-level defined name points to, in row order."""
        defined = self.workbook.defined_names.get(name)
        cells: list[Any] = []
        if defined is not None:
            try:
                for sheet, ref in defined.destinations:
                    found = self.workbook[sheet][ref]
                    if isinstance(found, tuple):
                        for row in found:
                            cells.extend(row if isinstance(row, tuple) else (row,))
                    else:
                        cells.append(found)
            except KeyError, ValueError, TypeError, AttributeError:
                cells = []
        if not cells and required:
            raise InvoiceTemplateError(
                f"This file is missing the template's named cell '{name}'"
            )
        return cells

    def value(self, name: str) -> Any:
        return self.cells(name)[0].value

    # Fields ------------------------------------------------------------------

    def parse(self) -> ParsedInvoice:
        version_cells = self.cells("Template_Version", required=False)
        version = (_text(version_cells[0].value) if version_cells else None) or ""
        if version != TEMPLATE_VERSION:
            raise InvoiceTemplateError(
                f"Unknown template version '{version[:40]}'; "
                f"this server reads {TEMPLATE_VERSION}"
            )

        direction = self.direction()
        invoice_number = _text(self.value("Invoice_Number"))
        issue_date = self.date("Issue_Date", "issue_date")
        due_date = self.date("Due_Date", "due_date")
        if issue_date and due_date and due_date < issue_date:
            self.warn(
                "due_before_issue",
                "Due date is before the issue date: please check both dates.",
                field="due_date",
            )
        currency = self.currency()
        total = self.total()
        counterparty_name = None
        if direction == "payable":
            counterparty_name = _text(self.value("Seller_Name"))
        elif direction == "receivable":
            counterparty_name = _text(self.value("Buyer_Name"))
        notes = _text(self.value("Notes"))

        # One cause, one warning: a field that already has a warning for an
        # unusable value, and the other party's name while the direction is
        # unknown, get no required_missing on top.
        missing = {
            "direction": direction is None and not self._has("direction_invalid"),
            "invoice_number": invoice_number is None,
            "issue_date": issue_date is None
            and not self._has("date_invalid", "issue_date"),
            "currency": currency is None and not self._has("currency_invalid"),
            "total": total is None,
            "counterparty_name": direction is not None and counterparty_name is None,
        }
        for name, is_missing in missing.items():
            if is_missing:
                self.warn(
                    "required_missing", _missing_message(name, direction), field=name
                )

        return ParsedInvoice(
            direction=direction,
            invoice_number=invoice_number,
            issue_date=issue_date,
            due_date=due_date,
            currency=currency,
            total=total,
            counterparty_name=counterparty_name,
            notes=notes,
            warnings=sorted(self.warnings, key=_warning_order),
        )

    def direction(self) -> str | None:
        raw = _text(self.value("Direction"))
        if raw is None:
            return None
        value = raw.lower()
        if value in ("payable", "receivable"):
            return value
        self.warn(
            "direction_invalid",
            "Direction must be Payable or Receivable: please pick one.",
            field="direction",
        )
        return None

    def date(self, name: str, field_name: str) -> dt.date | None:
        raw = self.value(name)
        if isinstance(raw, dt.datetime):
            return raw.date()
        if isinstance(raw, dt.date):
            return raw
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return None
        label = FIELD_LABELS[field_name]
        kind = "text" if isinstance(raw, str) else "a plain number"
        self.warn(
            "date_invalid",
            f"{label} is {kind}, not a date: please pick the date.",
            field=field_name,
        )
        return None

    def _has(self, code: str, field_name: str | None = None) -> bool:
        return any(
            w.code == code and (field_name is None or w.field == field_name)
            for w in self.warnings
        )

    def currency(self) -> str | None:
        raw = _text(self.value("Currency"))
        if raw is None:
            return None
        value = raw.upper()
        if CURRENCY_RE.match(value):
            return value
        self.warn(
            "currency_invalid",
            "Currency must be a three-letter code such as CAD or USD.",
            field="currency",
        )
        return None

    # The total ---------------------------------------------------------------

    def total(self) -> Decimal | None:
        cached = _money(self.value("Invoice_Total"))
        recomputed = self.lines_total()

        total = cached if cached is not None else recomputed
        if None not in (cached, recomputed) and abs(cached - recomputed) > CENT:
            self.warn(
                "total_mismatch",
                f"The invoice total ({cached}) doesn't match its lines "
                f"({recomputed}): the total in the file is used. Please check it.",
                field="total",
            )

        if total is not None and total <= 0:
            self.warn(
                "total_not_positive",
                "Invoice total must be more than zero.",
                field="total",
            )
        return total

    def lines_total(self) -> Decimal | None:
        """Sum of the line rows up to the first blank description; None when
        there are no lines. Uses each line's cached amounts when present and
        computes them from the typed inputs (the workbook's own rounding)
        otherwise."""
        columns = {name: self.cells(f"Line_{name}") for name in LINE_COLUMNS}
        total = Decimal(0)
        lines = 0
        ended = False
        for index, cell in enumerate(self.cells("Line_Description")):
            if _text(cell.value) is None:
                ended = True
                continue
            if ended:
                self.warn(
                    "lines_after_blank",
                    "Some lines come after an empty line and were not read: "
                    "please remove the empty line.",
                    row=cell.row,
                )
                break
            lines += 1
            line = {
                name: column[index].value if index < len(column) else None
                for name, column in columns.items()
            }
            quantity = _number(line["Quantity"])
            price = _number(line["UnitPrice"])
            rate2 = _number(line["TaxRate2"])
            if quantity is None or price is None or _text(line["Tax"]) is None:
                self.warn(
                    "line_incomplete",
                    "This line needs a quantity, a unit price and a tax "
                    "(pick 'No tax' if none applies).",
                    row=cell.row,
                )
            if _text(line["Tax2"]) is not None and rate2 is None:
                self.warn(
                    "tax2_missing_rate",
                    "This line names a second tax but has no rate for it.",
                    row=cell.row,
                )

            # Cached amounts when present, else the workbook's own formulas
            # (blank counts as 0, like Excel's N()).
            discount = _number(line["DiscountPct"]) or 0
            net = _cached_or(
                line["Net"], lambda: (quantity or 0) * (price or 0) * (1 - discount)
            )
            rate = _number(line["TaxRate"]) or 0
            tax = _cached_or(line["TaxAmount"], lambda: net * rate)
            tax2 = _cached_or(line["TaxAmount2"], lambda: net * (rate2 or 0))
            total += net + tax + tax2

        return _round2(total) if lines else None


# --- value helpers -----------------------------------------------------------


def _text(value: Any) -> str | None:
    """Trimmed text, or None for an empty cell. A whole number like 147.0
    becomes "147"."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    elif isinstance(value, dt.datetime) and value.time() == dt.time():
        value = value.date()
    return str(value).strip() or None


def _number(value: Any) -> Decimal | None:
    """A numeric cell as an exact Decimal (via str, never float arithmetic)."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    number = Decimal(str(value))  # str() of a number always converts
    return number if number.is_finite() else None


def _round2(value: Decimal | int) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _money(value: Any) -> Decimal | None:
    number = _number(value)
    return None if number is None else _round2(number)


def _cached_or(cached: Any, compute: Callable[[], Decimal | int]) -> Decimal:
    """A line's cached amount, or `compute()` rounded when the cell is empty.
    (Not `or`: a cached 0 is a real amount.)"""
    amount = _money(cached)
    return amount if amount is not None else _round2(compute())


def _missing_message(name: str, direction: str | None) -> str:
    if name == "counterparty_name":
        party = "seller" if direction == "payable" else "buyer"
        return f"The {party}'s name is empty: please fill it in."
    if name == "total":
        return "The invoice has no total and no lines: please fill them in."
    return f"{FIELD_LABELS[name]} is empty: please fill it in."


_FIELD_ORDER = [f.name for f in fields(ParsedInvoice)]


def _warning_order(warning: ParseWarning) -> tuple[int, int]:
    """Field warnings in form order, then line warnings by row."""
    position = _FIELD_ORDER.index(warning.field) if warning.field else len(_FIELD_ORDER)
    return position, warning.row or 0
