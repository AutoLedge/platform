"""Creating an invoice, shared by POST .../invoices and the dev seed."""

import uuid

from sqlalchemy.orm import Session

from autoledge.models import Invoice
from autoledge.schemas.invoice import InvoiceCreate
from autoledge.services import counterparties


def new_invoice(
    db: Session,
    business_id: uuid.UUID,
    created_by: uuid.UUID | None,
    data: InvoiceCreate,
) -> Invoice:
    """The invoice for `data`, not yet added to the session. Its counterparty is
    found by name (ignoring case, accents, punctuation and legal forms) or
    created."""
    counterparty = counterparties.get_or_create(db, business_id, data.counterparty_name)
    return Invoice(
        **data.model_dump(exclude={"counterparty_name"}),
        business_id=business_id,
        counterparty_id=counterparty.id,
        created_by=created_by,
    )
