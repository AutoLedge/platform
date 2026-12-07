import datetime as dt
import enum
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from autoledge.db.base import Base, Money


class MatchStatus(enum.StrEnum):
    CONFIRMED = "confirmed"  # a member says this transaction paid this invoice
    REJECTED = "rejected"  # a member says it didn't: never suggest the pair again


class MatchSource(enum.StrEnum):
    SUGGESTED = "suggested"  # decided from a suggestion
    MANUAL = "manual"  # picked by hand from the candidates


def _text_enum(enum_cls: type[enum.StrEnum]) -> Enum:
    # Text plus a CHECK, like InvoiceDirection. Autogenerate won't notice if the
    # enum changes: replace the CHECK constraint in a migration.
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=False,
        length=20,
        values_callable=lambda members: [m.value for m in members],
    )


class ReconciliationMatch(Base):
    """A member's decision about one (invoice, transaction) pair.

    Only decisions are stored: suggestions are computed on read. A confirmed
    match allocates `amount` of the transaction to the invoice (one
    transaction can pay several invoices and one invoice can be paid by
    several transactions); invoices.amount_matched is recomputed from the sum
    of an invoice's confirmed amounts. A rejected match stores no amount and
    keeps the pair out of the suggestions. Changing a decision means deleting
    the row (unmatch) and deciding again, so rows are never updated.
    """

    __tablename__ = "reconciliation_matches"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"),
    )
    # Each with business_id, a composite foreign key (below), so a match can
    # never join an invoice and a transaction of different businesses.
    invoice_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid)

    # Confirmed: the part of the transaction allocated to the invoice (> 0).
    # Rejected: null.
    amount: Mapped[Decimal | None] = mapped_column(Money)

    status: Mapped[MatchStatus] = mapped_column(_text_enum(MatchStatus))
    source: Mapped[MatchSource] = mapped_column(_text_enum(MatchSource))

    # What the engine thought of the pair when it was decided, computed by the
    # server (never taken from the client): 0..100 and a list of
    # {code, points, detail}.
    score: Mapped[int | None] = mapped_column(Integer)
    reasons: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)

    # SET NULL: deleting a user never deletes a business's records.
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"),
    )
    decided_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    __mapper_args__ = {"eager_defaults": True}

    __table_args__ = (
        # CASCADE: deleting an invoice deletes the decisions about it (the
        # invoice routes refuse to delete one with a confirmed match).
        ForeignKeyConstraint(
            ["invoice_id", "business_id"],
            ["invoices.id", "invoices.business_id"],
            ondelete="CASCADE",
            name="reconciliation_matches_invoice_id_business_id_fkey",
        ),
        # NO ACTION: a transaction with matches can't be deleted. Sync never
        # deletes transactions (it sets removed_at), and deleting a whole
        # business still works because both rows go in the same statement.
        ForeignKeyConstraint(
            ["transaction_id", "business_id"],
            ["transactions.id", "transactions.business_id"],
            name="reconciliation_matches_transaction_id_business_id_fkey",
        ),
        # One decision per pair. Also serves lookups by invoice_id.
        UniqueConstraint(
            "invoice_id",
            "transaction_id",
            name="reconciliation_matches_invoice_id_transaction_id_key",
        ),
        # "This transaction's matches": allocation sums, candidates, and the
        # transaction foreign key.
        Index("reconciliation_matches_transaction_id_idx", "transaction_id"),
        CheckConstraint(
            "status in ({})".format(", ".join(f"'{s.value}'" for s in MatchStatus)),
            name="status",
        ),
        CheckConstraint(
            "source in ({})".format(", ".join(f"'{s.value}'" for s in MatchSource)),
            name="source",
        ),
        CheckConstraint(
            "status <> 'confirmed' OR (amount IS NOT NULL AND amount > 0)",
            name="confirmed_amount",
        ),
        CheckConstraint(
            "status <> 'rejected' OR amount IS NULL",
            name="rejected_amount",
        ),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
    )

    def __repr__(self) -> str:
        return (
            f"<ReconciliationMatch id={self.id} invoice_id={self.invoice_id} "
            f"transaction_id={self.transaction_id} status={self.status}>"
        )
