"""Invoices of one business. Any member.

POST /businesses/{business_id}/invoices/parse   read an Invoice Template v1
                                                workbook; saves nothing

Static paths such as /invoices/parse are registered before
/invoices/{invoice_id}, so an id route can never shadow them.
"""

from typing import Annotated

from fastapi import File, HTTPException, UploadFile, status

from autoledge.api.routers import business_router
from autoledge.schemas.invoice import (
    InvoiceParseFields,
    InvoiceParseResponse,
    ParseWarningResponse,
)
from autoledge.services.invoice_parser import (
    TEMPLATE_VERSION,
    InvoiceTemplateError,
    parse_invoice,
)

router = business_router(tags=["invoices"])

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB, the invoice-files bucket's limit too


def read_upload(file: UploadFile) -> bytes:
    """The uploaded bytes, reading at most 5 MB + 1 byte. 413 when larger."""
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, detail="File is larger than 5 MB"
        )
    return data


@router.post("/invoices/parse")
def parse_invoice_file(
    file: Annotated[UploadFile, File(description="An Invoice Template v1 .xlsx")],
) -> InvoiceParseResponse:
    """The invoice fields in the file, and warnings for anything to fix.

    Writes nothing: the person reviews the fields, then saves the invoice and
    uploads the file again with it.
    """
    data = read_upload(file)
    try:
        parsed = parse_invoice(data)
    except InvoiceTemplateError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    return InvoiceParseResponse(
        template_version=TEMPLATE_VERSION,
        fields=InvoiceParseFields(
            direction=parsed.direction,
            invoice_number=parsed.invoice_number,
            issue_date=parsed.issue_date,
            due_date=parsed.due_date,
            currency=parsed.currency,
            total=parsed.total,
            counterparty_name=parsed.counterparty_name,
            notes=parsed.notes,
        ),
        warnings=[
            ParseWarningResponse(
                code=w.code, message=w.message, field=w.field, row=w.row
            )
            for w in parsed.warnings
        ],
    )
