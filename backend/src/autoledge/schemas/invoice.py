import datetime as dt
from decimal import Decimal

from pydantic import BaseModel

from autoledge.models import InvoiceDirection


class ParseWarningResponse(BaseModel):
    """Something in the file a person should check or fix before saving."""

    code: str
    message: str
    field: str | None  # the field in `fields` it is about, if any
    row: int | None  # the worksheet row, for line warnings


class InvoiceParseFields(BaseModel):
    """The invoice as read from the file. Any field can be null: the person
    fills it in on the review form."""

    direction: InvoiceDirection | None
    invoice_number: str | None
    issue_date: dt.date | None
    due_date: dt.date | None
    currency: str | None
    total: Decimal | None
    counterparty_name: str | None
    notes: str | None


class InvoiceParseResponse(BaseModel):
    template_version: str  # "AL-INV-1"
    fields: InvoiceParseFields
    warnings: list[ParseWarningResponse]
