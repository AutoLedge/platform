"""Test workbooks, all derived from the committed template fixture so they stay
in step with it. Must not import autoledge (see tests/support.py)."""

import io
import zipfile
from collections.abc import Callable
from pathlib import Path

import openpyxl

FIXTURE = Path(__file__).parent / "fixtures" / "invoice_template_v1.xlsx"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Line column -> defined name, for set_line().
LINE_NAMES = {
    "description": "Line_Description",
    "quantity": "Line_Quantity",
    "unit": "Line_Unit",
    "unit_price": "Line_UnitPrice",
    "discount": "Line_DiscountPct",
    "tax": "Line_Tax",
    "tax_rate": "Line_TaxRate",
    "tax2": "Line_Tax2",
    "tax_rate2": "Line_TaxRate2",
}


def template_bytes() -> bytes:
    """The fixture exactly as committed (Excel saved it: cached values present)."""
    return FIXTURE.read_bytes()


def workbook_bytes(mutate: Callable | None = None) -> bytes:
    """The template with `mutate(workbook)` applied. Saving with openpyxl drops the
    cached formula values, so the result is exactly the 'script-made file with no
    cached total' the parser must handle."""
    workbook = openpyxl.load_workbook(FIXTURE)
    if mutate is not None:
        mutate(workbook)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def cells(workbook, name: str) -> list:
    """The cells of a defined name, in row order."""
    found = []
    for sheet, ref in workbook.defined_names[name].destinations:
        target = workbook[sheet][ref]
        if isinstance(target, tuple):
            for row in target:
                found.extend(row if isinstance(row, tuple) else (row,))
        else:
            found.append(target)
    return found


def set_cell(workbook, name: str, value) -> None:
    cells(workbook, name)[0].value = value


def set_line(workbook, index: int, **values) -> None:
    """set_line(wb, 0, description="x", quantity=1, ...) on line `index` (0-24)."""
    for key, value in values.items():
        cells(workbook, LINE_NAMES[key])[index].value = value


def clear_lines(workbook) -> None:
    """Empty every typed line input (the formula columns stay formulas)."""
    for name in LINE_NAMES.values():
        for cell in cells(workbook, name):
            cell.value = None


def rezip(data: bytes, *, add=None, replace=None, drop=()) -> bytes:
    """A copy of the zip `data` with members added, replaced or dropped."""
    add, replace = add or {}, replace or {}
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for member in source.infolist():
            if member.filename in drop:
                continue
            content = replace.get(member.filename, source.read(member.filename))
            target.writestr(member.filename, content)
        for name, content in add.items():
            target.writestr(name, content)
    return out.getvalue()
