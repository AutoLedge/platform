from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from autoledge.models.alert import AlertCategory

class AlertResponse(BaseModel):
    """Alert responses"""

    id: UUID
    business_id: UUID
    account_id: UUID | None
    alert_cat: AlertCategory
    alert_title: str
    alert_message: str
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}
    
class AlertsListResponse(BaseModel):
    """List of alerts"""
    
    # List, limit, and count of alerts
    alerts: list[AlertResponse]
    total: int
    limit: int
