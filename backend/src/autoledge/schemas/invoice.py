import datetime as dt
import re
import uuid
from decimal import Decimal
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from autoledge.models import InvoiceDirection, ReconciliationStatus
from autoledge.services.counterparties import normalize_name


def _has_letter_or_digit(name: str) -> str:
    if not normalize_name(name):
        raise ValueError("must contain a letter or a digit")
    return name


def _currency_code(code: str) -> str:
    code = code.upper()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ValueError("must be a three-letter currency code such as CAD")
    return code


CounterpartyName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(_has_letter_or_digit),
]
InvoiceNumber = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Currency = Annotated[
    str, StringConstraints(strip_whitespace=True), AfterValidator(_currency_code)
]
# Over 0, at most 2 decimal places and 15 digits.
Total = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=2)]
# Trimmed; blank becomes null.
Notes = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=2000),
    AfterValidator(lambda text: text or None),
]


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


# --- invoices ----------------------------------------------------------------


class InvoiceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counterparty_name: CounterpartyName
    direction: InvoiceDirection
    invoice_number: InvoiceNumber
    issue_date: dt.date
    due_date: dt.date | None = None
    currency: Currency
    total: Total
    notes: Notes | None = None

    @model_validator(mode="after")
    def _due_not_before_issue(self) -> Self:
        if self.due_date is not None and self.due_date < self.issue_date:
            raise ValueError("due_date can't be before issue_date")
        return self


class InvoiceUpdate(BaseModel):
    """Only the fields sent are changed (model_fields_set). due_date and notes
    may be sent as null to clear them; the other fields can't be null."""

    model_config = ConfigDict(extra="forbid")

    counterparty_name: CounterpartyName | None = None
    direction: InvoiceDirection | None = None
    invoice_number: InvoiceNumber | None = None
    issue_date: dt.date | None = None
    due_date: dt.date | None = None
    currency: Currency | None = None
    total: Total | None = None
    notes: Notes | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Send at least one field to change")
        for name in self.model_fields_set - {"due_date", "notes"}:
            if getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        return self


class InvoiceFileInfo(BaseModel):
    """The invoice's stored file. Never its storage path."""

    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    uploaded_at: dt.datetime


class InvoiceFileDownload(BaseModel):
    """A short-lived link to the file. The URL is a credential: never stored."""

    url: str
    filename: str
    expires_in: int


class InvoiceResponse(BaseModel):
    id: uuid.UUID
    counterparty_id: uuid.UUID
    counterparty_name: str
    direction: InvoiceDirection
    invoice_number: str
    issue_date: dt.date
    due_date: dt.date | None
    currency: str
    total: Decimal
    amount_matched: Decimal
    remaining: Decimal  # total - amount_matched - amount_written_off
    reconciliation_status: ReconciliationStatus
    overdue: bool  # due before today (UTC) and not fully matched
    notes: str | None
    has_file: bool
    created_at: dt.datetime
    updated_at: dt.datetime


class InvoiceDetail(InvoiceResponse):
    file: InvoiceFileInfo | None
    # The creator's profile name; null when unknown, the user is gone or the
    # profile has no name.
    created_by_name: str | None
    # Confirmed matches only (rejected decisions don't count).
    matched_transaction_count: int


class InvoicePage(BaseModel):
    items: list[InvoiceResponse]
    # Pass back as ?cursor= for the next page; null = last page.
    next_cursor: str | None


class InvoiceTabCounts(BaseModel):
    """GET /invoices/counts: how many invoices each status tab would list
    with the same filters. total is every tab together (no tab applied)."""

    total: int
    unmatched: int
    partial: int
    matched: int


# --- counterparties ----------------------------------------------------------


class CounterpartyResponse(BaseModel):
    id: uuid.UUID
    name: str
    # The counterparty's invoices: all of them, or one direction's when the
    # request asks for a `direction`.
    invoice_count: int
