"""Generate the current baseline forecast for one business."""

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError

from autoledge.api.deps import CurrentBusiness, DbSession
from autoledge.api.routers import business_router
from autoledge.schemas.forecast import ForecastErrorResponse, ForecastResponse
from autoledge.services.forecast import (
    SUPPORTED_PERIODS,
    CashFlowForecastService,
    ForecastDataCondition,
)

router = business_router(tags=["forecast"])


@router.get(
    "/forecast",
    response_model=ForecastResponse,
    responses={
        status.HTTP_409_CONFLICT: {
            "model": ForecastErrorResponse,
            "description": "The business data does not meet forecast requirements.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ForecastErrorResponse,
            "description": "The requested forecast period is not supported.",
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ForecastErrorResponse,
            "description": "The forecast could not be persisted.",
        },
    },
)
def get_forecast(
    ctx: CurrentBusiness,
    db: DbSession,
    period: int,
) -> ForecastResponse:
    """Generate or update this business's one baseline for the selected days."""
    if period not in SUPPORTED_PERIODS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "FORECAST_PERIOD_UNSUPPORTED",
                "message": "Choose a forecast period of 30, 60, or 90 days.",
            },
        )

    try:
        return CashFlowForecastService(db).generate_or_update_baseline(
            ctx.business.id,
            period,
        )
    except ForecastDataCondition as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "FORECAST_UNAVAILABLE",
                "message": "The forecast could not be saved right now. Try again later.",
            },
        ) from exc
