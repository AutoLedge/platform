import datetime as dt
import enum
import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from autoledge.db.base import Base, Money


class ResolutionAction(enum.StrEnum):
    WRITE_OFF = "write_off"  # a short payment: the gap is settled
    CREDIT = "credit"  # an overpayment kept as a credit
    NOT_DUPLICATE = "not_duplicate"
    PAID_OUTSIDE = "paid_outside"  # an overdue invoice paid outside the bank
    EXPECTED = "expected"  # an unusual amount that was expected
    DISMISS = "dismiss"


class DiscrepancyResolution(Base):
    """A member's decision about one discrepancy, and the audit trail.

    Discrepancies are computed on read; only decisions are stored, under the
    discrepancy's key (its kind and records), so a resolved one never comes
    back for the same records. A write-off or paid-outside decision also adds
    `amount` to the invoice's amount_written_off; reopening takes it back and
    deletes the row.
    """

    __tablename__ = "discrepancy_resolutions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"),
    )
    key: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    action: Mapped[ResolutionAction] = mapped_column(
        Enum(
            ResolutionAction,
            native_enum=False,
            create_constraint=False,
            length=20,
            values_callable=lambda actions: [a.value for a in actions],
        ),
    )
    # The amount the discrepancy was about when it was resolved; for a
    # write-off, what was written off the invoice.
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(Text)
    # The invoice written off, for write_off and paid_outside.
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    note: Mapped[str | None] = mapped_column(Text)

    # SET NULL: deleting a user never deletes a business's records.
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"),
    )
    resolved_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    __mapper_args__ = {"eager_defaults": True}

    __table_args__ = (
        # CASCADE: deleting an invoice deletes the decisions about it.
        ForeignKeyConstraint(
            ["invoice_id", "business_id"],
            ["invoices.id", "invoices.business_id"],
            ondelete="CASCADE",
            name="discrepancy_resolutions_invoice_id_business_id_fkey",
        ),
        UniqueConstraint(
            "business_id", "key", name="discrepancy_resolutions_business_id_key_key"
        ),
        Index("discrepancy_resolutions_invoice_id_idx", "invoice_id"),
        CheckConstraint(
            "action in ({})".format(
                ", ".join(f"'{a.value}'" for a in ResolutionAction)
            ),
            name="action",
        ),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
        CheckConstraint(
            "action NOT IN ('write_off', 'paid_outside') OR invoice_id IS NOT NULL",
            name="write_off_invoice",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<DiscrepancyResolution id={self.id} kind={self.kind} "
            f"action={self.action}>"
        )
