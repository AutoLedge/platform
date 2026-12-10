import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from autoledge.models.alert import Alert, AlertCategory
from autoledge.api.routers import business_router
from autoledge.api.deps import CurrentBusiness, DbSession
from autoledge.schemas.alert import AlertResponse, AlertsListResponse

router = business_router(tags=["alerts"])

MAX_ALERT_LIMIT = 50

@router.get("/alerts")
def list_alerts(
    ctx: CurrentBusiness,
    db: DbSession,
    is_read: bool | None = None,
    alert_cat: AlertCategory | None = None,
    limit: int = MAX_ALERT_LIMIT) -> AlertsListResponse:
    """List alerts for the business sorted by newest"""
    query = select(Alert).where(Alert.business_id == ctx.business.id)

    # If filtering by alert category or wether alert has been read:
    if (is_read is not None):
        query = query.where(Alert.is_read == is_read)

    if (alert_cat is not None):
        query = query.where(Alert.alert_cat == alert_cat)

    # Count total # of alerts
    total = db.scalar(select(func.count(Alert.id)).where(Alert.business_id == ctx.business.id))

    # Retrieve
    alerts = db.scalars(query.order_by(Alert.created_at.desc()).limit(limit)).all()
    
    return AlertsListResponse(alerts=[AlertResponse.model_validate(alert) for alert in alerts], total=total,
                             limit=limit)

@router.patch("/alerts/{alert_id}")
def mark_as_read_alert(
    alert_id: uuid.UUID,
    ctx: CurrentBusiness,
    db: DbSession) -> AlertResponse:
    """Mark an alert as being read"""

    # Find the alert
    alert = db.get_one(Alert, alert_id, options=[...])

    # Ensure the alert belongs to this business
    if alert.business_id != ctx.business.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)

    alert.is_read = True

    return AlertResponse.model_validate(alert)

@router.delete("/alerts/{alert_id}")
def delete_alert(
    alert_id: uuid.UUID,
    ctx: CurrentBusiness,
    db: DbSession) -> None:
    """Remove alert from the system"""

    # Find the alert
    alert = db.get_one(Alert, alert_id)
    
    # Ensure the alert belongs to this business
    if alert.business_id != ctx.business.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    
    # Delete/update database
    db.delete(alert)
    db.commit()