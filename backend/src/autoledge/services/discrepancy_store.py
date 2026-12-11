"""Discrepancies, database half: loads the views, runs the pure detectors
(services/discrepancies.py), drops what was already resolved, and stores the
decisions with who made them and when.

Locking follows reconciliation_store: a write-off locks its invoice row
before reading what is left on it. Functions flush but never commit.
Errors are ReconciliationError subclasses, so the routes map them the same
way (404, 422, 409).
"""

import dataclasses
import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autoledge.models import DiscrepancyResolution, Invoice, ResolutionAction
from autoledge.services import discrepancies as detectors
from autoledge.services.discrepancies import Discrepancy
from autoledge.services.reconciliation_store import (
    ConflictError,
    InvalidError,
    InvoiceRow,
    NotFoundError,
    TransactionRow,
    _invoice_rows,
    _transaction_rows,
    lock_invoice,
)

# What each kind may be resolved with. Dismiss (with a note) fits every kind.
ACTIONS: dict[str, set[ResolutionAction]] = {
    detectors.SHORT_PAID: {ResolutionAction.WRITE_OFF},
    detectors.OVERPAID: {ResolutionAction.CREDIT},
    detectors.OVERDUE_UNPAID: {ResolutionAction.PAID_OUTSIDE},
    detectors.DUPLICATE_INVOICE: {ResolutionAction.NOT_DUPLICATE},
    detectors.DUPLICATE_PAYMENT: {ResolutionAction.NOT_DUPLICATE},
    detectors.UNUSUAL_TRANSACTION: {ResolutionAction.EXPECTED},
}
WRITES_OFF = {ResolutionAction.WRITE_OFF, ResolutionAction.PAID_OUTSIDE}


@dataclasses.dataclass(frozen=True)
class Found:
    """The open discrepancies, with the rows they name (for the responses)."""

    items: list[Discrepancy]
    invoices: dict[uuid.UUID, InvoiceRow]
    transactions: dict[uuid.UUID, TransactionRow]


def _resolved_keys(db: Session, business_id: uuid.UUID) -> set[str]:
    return set(
        db.scalars(
            select(DiscrepancyResolution.key).where(
                DiscrepancyResolution.business_id == business_id
            )
        )
    )


def open_discrepancies(db: Session, business_id: uuid.UUID, today: dt.date) -> Found:
    """Every unresolved discrepancy of the business, most severe first. Three
    queries, whatever the amount of data."""
    invoices = {
        row.invoice.id: row
        for row in _invoice_rows(db, Invoice.business_id == business_id)
    }
    transactions = {
        row.txn.id: row for row in _transaction_rows(db, business_id, lambda _: True)
    }
    resolved = _resolved_keys(db, business_id)
    found = detectors.detect(
        [row.view for row in invoices.values()],
        [row.view for row in transactions.values()],
        today,
    )
    return Found(
        items=[item for item in found if item.key not in resolved],
        invoices=invoices,
        transactions=transactions,
    )


def resolve(
    db: Session,
    business_id: uuid.UUID,
    key: str,
    action: ResolutionAction,
    note: str | None,
    user_id: uuid.UUID,
    today: dt.date,
    amount: Decimal | None = None,
) -> DiscrepancyResolution:
    """Record the decision about the open discrepancy `key`. A write-off
    settles `amount` of the invoice (by default all that is left); the other
    actions only record, and take no amount."""
    note = (note or "").strip() or None
    found = next(
        (
            item
            for item in open_discrepancies(db, business_id, today).items
            if item.key == key
        ),
        None,
    )
    if found is None:
        raise NotFoundError("This discrepancy is no longer open")
    if action != ResolutionAction.DISMISS and action not in ACTIONS[found.kind]:
        raise InvalidError("That action doesn't fit this kind of discrepancy")
    if action == ResolutionAction.DISMISS and note is None:
        raise InvalidError("Say why the discrepancy is being dismissed")
    if amount is not None and action not in WRITES_OFF:
        raise InvalidError("Only a write-off takes an amount")
    if amount is not None and amount <= 0:
        raise InvalidError("The amount must be above 0")

    invoice_id = None
    recorded = found.amount
    if action in WRITES_OFF:
        invoice_id = found.invoice_ids[0]
        invoice = lock_invoice(db, business_id, invoice_id)
        left = invoice.total - invoice.amount_matched - invoice.amount_written_off
        if left <= 0:
            raise ConflictError("Nothing is left on this invoice to write off")
        if amount is not None and amount > left:
            raise InvalidError("That is more than is left on the invoice")
        recorded = left if amount is None else amount
        invoice.amount_written_off += recorded

    resolution = DiscrepancyResolution(
        business_id=business_id,
        key=key,
        kind=found.kind,
        action=action,
        amount=recorded,
        currency=found.currency,
        invoice_id=invoice_id,
        note=note,
        resolved_by=user_id,
    )
    try:
        with db.begin_nested():
            db.add(resolution)
    except IntegrityError:
        raise ConflictError("This discrepancy was just resolved") from None
    return resolution


def resolutions(db: Session, business_id: uuid.UUID) -> list[DiscrepancyResolution]:
    """The business's decisions, newest first: the audit trail."""
    return list(
        db.scalars(
            select(DiscrepancyResolution)
            .where(DiscrepancyResolution.business_id == business_id)
            .order_by(
                DiscrepancyResolution.resolved_at.desc(), DiscrepancyResolution.id
            )
        )
    )


def reopen(db: Session, business_id: uuid.UUID, key: str) -> None:
    """Undo the decision about `key`: a write-off is taken back off the
    invoice, and the discrepancy shows again if it still holds."""
    resolution = db.scalar(
        select(DiscrepancyResolution)
        .where(
            DiscrepancyResolution.key == key,
            DiscrepancyResolution.business_id == business_id,
        )
        .with_for_update()
    )
    if resolution is None:
        raise NotFoundError("Resolution not found")
    if resolution.invoice_id is not None and resolution.action in WRITES_OFF:
        invoice = lock_invoice(db, business_id, resolution.invoice_id)
        invoice.amount_written_off = max(
            invoice.amount_written_off - resolution.amount, Decimal("0")
        )
    db.delete(resolution)
    db.flush()
