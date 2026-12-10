import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Index, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from autoledge.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from autoledge.models.business import Business
    from autoledge.models.account import FinancialAccount

class AlertCategory(str, Enum):
    """Different possible alert types."""
    LOW_ACC_BALANCE = "low_acc_balance" # Account balance drops below a certain level
    NEW_VENDOR = "new_vendor" # When new vendor appears in transaction list
    HIGH_PURCHASE = "high_purchase" # When a purchase of a high value appears
    ACC_ACTIVE_STATUS = "acc_act_status" # When a account changes from being
    # currently active to inactive or vice-versa
    NEW_ACC_CREATION = "new_acc_created" # When a new account is detected
    ACC_CURR_CHANGE = "acc_curr_change" # When the currency of the account is changed

class Alert():
    """Alerts generated during plaid sync, regarding new transactions and account changes"""

    __tablename__ = "alerts"

    # Alert ID
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )

    # Business associated with the alert
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"),
        unique=True,
    )

    # Account associated with the alert includes NULL for sync errors
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="SET NULL"),
        unique=True,
    )

    # Category for the alert generated
    alert_cat: Mapped[AlertCategory] = mapped_column(SQLEnum(AlertCategory), index=True)

    # Message contained within the alert
    alert_title: Mapped[str] = mapped_column(Text)

    # Message contained within the alert
    alert_message: Mapped[str] = mapped_column(Text)

    # Has this message been read?
    is_read: Mapped[bool] = mapped_column(default=False)
    
    # Relationships to business/account objects
    business: Mapped["Business"] = relationship()
    account: Mapped["FinancialAccount"] = relationship()