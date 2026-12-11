import datetime as dt
import enum
import uuid
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from autoledge.db.base import Base, Money, TimestampMixin


class InvoiceDirection(enum.StrEnum):
    PAYABLE = "payable"  # a bill the business must pay (from a vendor)
    RECEIVABLE = "receivable"  # an invoice the business issued (to a customer)


class ReconciliationStatus(enum.StrEnum):
    """The values of invoices.reconciliation_status (a generated column)."""

    UNMATCHED = "unmatched"
    PARTIAL = "partial"
    MATCHED = "matched"


class Counterparty(TimestampMixin, Base):
    """A vendor or customer of a business.

    One table for both: an invoice's direction says which role the
    counterparty plays on it. normalized_name is set by the invoice service
    (never by the client) and is what duplicate detection compares.
    """

    __tablename__ = "counterparties"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"),
    )
    # As typed by the user; shown in the UI.
    name: Mapped[str] = mapped_column(Text)
    normalized_name: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        # One counterparty per normalised name in a business.
        UniqueConstraint(
            "business_id",
            "normalized_name",
            name="counterparties_business_id_normalized_name_key",
        ),
        # (id, business_id) is already unique because id is; declared so
        # invoices can reference both columns and the database can check that
        # an invoice's counterparty belongs to the same business.
        UniqueConstraint("id", "business_id", name="counterparties_id_business_id_key"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint(
            "btrim(normalized_name) <> ''", name="normalized_name_not_blank"
        ),
    )

    def __repr__(self) -> str:
        return f"<Counterparty id={self.id} name={self.name!r}>"


class Invoice(TimestampMixin, Base):
    """A bill to pay (payable) or an invoice issued (receivable).

    amount_matched is how much of the total bank transactions have paid so
    far; reconciliation_status is generated from it by the database, so it can
    never disagree with the amounts.
    """

    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"),
    )
    # With business_id, a composite foreign key to counterparties (below).
    counterparty_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    # Text plus a CHECK, like MembershipRole. Autogenerate won't notice if
    # InvoiceDirection changes: replace invoices_direction_check in a migration.
    direction: Mapped[InvoiceDirection] = mapped_column(
        Enum(
            InvoiceDirection,
            native_enum=False,
            create_constraint=False,
            length=20,
            values_callable=lambda directions: [d.value for d in directions],
        ),
    )

    # Required: duplicate detection depends on it.
    invoice_number: Mapped[str] = mapped_column(Text)
    issue_date: Mapped[dt.date] = mapped_column(Date)
    due_date: Mapped[dt.date | None] = mapped_column(Date)

    # Any three uppercase letters; the upload template limits the choice.
    currency: Mapped[str] = mapped_column(Text)
    total: Mapped[Decimal] = mapped_column(Money)
    amount_matched: Mapped[Decimal] = mapped_column(Money, server_default=text("0"))
    # Settled without a bank payment: a short payment written off, or the
    # invoice marked paid outside the bank. Counts toward the status.
    amount_written_off: Mapped[Decimal] = mapped_column(Money, server_default=text("0"))

    # Generated and stored by the database; the application never writes it.
    reconciliation_status: Mapped[str] = mapped_column(
        Text,
        Computed(
            "CASE WHEN amount_matched + amount_written_off = 0 THEN 'unmatched' "
            "WHEN amount_matched + amount_written_off < total THEN 'partial' "
            "ELSE 'matched' END",
            persisted=True,
        ),
    )

    notes: Mapped[str | None] = mapped_column(Text)

    # SET NULL: deleting a user never deletes a business's records.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"),
    )

    # Return the generated status (and timestamps) after INSERT/UPDATE.
    __mapper_args__ = {"eager_defaults": True}

    __table_args__ = (
        # The counterparty must belong to the invoice's business. RESTRICT: a
        # counterparty can't be deleted while invoices use it.
        ForeignKeyConstraint(
            ["counterparty_id", "business_id"],
            ["counterparties.id", "counterparties.business_id"],
            ondelete="RESTRICT",
            name="invoices_counterparty_id_business_id_fkey",
        ),
        # The same invoice isn't entered twice. The same number is fine for
        # another counterparty or the other direction. (The Postgres-style
        # name with every column would pass the 63-character limit.)
        UniqueConstraint(
            "business_id",
            "counterparty_id",
            "direction",
            "invoice_number",
            name="invoices_business_counterparty_direction_number_key",
        ),
        # Target of invoice_files' composite foreign key.
        UniqueConstraint("id", "business_id", name="invoices_id_business_id_key"),
        # The invoice list: one business, newest issue date first, keyset on id.
        Index("invoices_business_issue_date_idx", "business_id", "issue_date", "id"),
        CheckConstraint(
            "direction in ({})".format(
                ", ".join(f"'{d.value}'" for d in InvoiceDirection)
            ),
            name="direction",
        ),
        CheckConstraint("btrim(invoice_number) <> ''", name="invoice_number_not_blank"),
        CheckConstraint("due_date IS NULL OR due_date >= issue_date", name="dates"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("total > 0", name="total_positive"),
        CheckConstraint(
            "amount_matched >= 0 AND amount_matched <= total",
            name="amount_matched_range",
        ),
        CheckConstraint(
            "amount_written_off >= 0 AND amount_matched + amount_written_off <= total",
            name="amount_written_off_range",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<Invoice id={self.id} number={self.invoice_number!r} "
            f"direction={self.direction} total={self.total} {self.currency}>"
        )


class InvoiceFile(Base):
    """The uploaded file of an invoice (at most one per invoice).

    The object itself lives in Storage at storage_path; the service removes it
    when the row goes. Replacing a file deletes this row and inserts a new one,
    so there is no updated_at.
    """

    __tablename__ = "invoice_files"

    # Also the last part of the storage path.
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"),
    )
    # With business_id, a composite foreign key to invoices (below). Unique on
    # its own: one file per invoice.
    invoice_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)

    storage_path: Mapped[str] = mapped_column(Text, unique=True)
    original_filename: Mapped[str] = mapped_column(Text)  # display only
    content_type: Mapped[str] = mapped_column(Text)
    # The size limit is enforced by the API, not here.
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(Text)

    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"),
    )

    # Same definition as TimestampMixin.created_at.
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    __table_args__ = (
        # The invoice must belong to the file's business. CASCADE: deleting an
        # invoice deletes its file row (the service removes the stored object).
        ForeignKeyConstraint(
            ["invoice_id", "business_id"],
            ["invoices.id", "invoices.business_id"],
            ondelete="CASCADE",
            name="invoice_files_invoice_id_business_id_fkey",
        ),
        CheckConstraint("size_bytes > 0", name="size_bytes_positive"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),
    )

    def __repr__(self) -> str:
        return (
            f"<InvoiceFile id={self.id} invoice_id={self.invoice_id} "
            f"filename={self.original_filename!r}>"
        )
