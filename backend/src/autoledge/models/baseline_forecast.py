import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Integer, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from autoledge.db.base import Base, Money, TimestampMixin


class BaselineForecast(TimestampMixin, Base):
    """The current baseline projection for one business (BR019)."""

    __tablename__ = "baseline_forecasts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"),
        unique=True,
    )
    period: Mapped[int] = mapped_column(Integer)
    projected_cash_position: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("period in (30, 60, 90)", name="supported_period"),
    )
