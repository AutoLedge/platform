import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import select

from autoledge.models import (
    BaselineForecast,
    FinancialAccount,
    PlaidEnvironment,
    PlaidItem,
    Transaction,
)
from autoledge.services.forecast import (
    BaselineForecastGenerator,
    CashFlowForecastService,
)
from tests.factories import make_business, make_user


def _make_forecastable_business(db_session, *, transactions=((90, 1),)):
    """A business with one fresh, fully synced CAD chequing account.

    `transactions` holds (Plaid amount, days ago) pairs: positive = money out.
    """
    user = make_user(db_session)
    business = make_business(db_session, user)
    now = dt.datetime.now(dt.UTC)
    item = PlaidItem(
        business_id=business.id,
        plaid_item_id="test-item-forecast",
        access_token_ciphertext="test-ciphertext",
        plaid_environment=PlaidEnvironment.SANDBOX,
        history_complete=True,
        last_synced_at=now,
    )
    db_session.add(item)
    db_session.flush()

    account = FinancialAccount(
        business_id=business.id,
        plaid_item_id=item.id,
        plaid_account_id="test-account-forecast",
        name="Test Chequing",
        mask="1234",
        type="depository",
        currency="CAD",
        current_balance=Decimal("1000.00"),
        balance_as_of=now,
    )
    db_session.add(account)
    db_session.flush()
    for index, (amount, days_ago) in enumerate(transactions):
        db_session.add(
            Transaction(
                business_id=business.id,
                account_id=account.id,
                plaid_transaction_id=f"test-transaction-forecast-{index}",
                amount=Decimal(str(amount)),
                currency="CAD",
                date=now.date() - dt.timedelta(days=days_ago),
                pending=False,
                description="Test transaction",
                merchant_name="Test Merchant",
            )
        )
    db_session.flush()
    return user, business, now


@pytest.mark.parametrize("period", [30, 60, 90])
def test_get_forecast_returns_lightgbm_daily_projections_and_persists_baseline(
    period, client, db_session, headers_for
):
    user, business, now = _make_forecastable_business(db_session)

    response = client.get(
        f"/businesses/{business.id}/forecast?period={period}",
        headers=headers_for(user),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == period
    assert body["method"] == "lightgbm"
    assert body["currency"] == "CAD"
    points = body["daily_projections"]
    assert len(points) == period + 1
    assert [point["date"] for point in points] == [
        (now.date() + dt.timedelta(days=day)).isoformat() for day in range(period + 1)
    ]
    # Day 0 is today's balance; every value is a finite money amount.
    assert Decimal(points[0]["projected_cash_position"]) == Decimal("1000")
    assert all(
        Decimal(point["projected_cash_position"]).is_finite() for point in points
    )
    assert body["projected_cash_position"] == points[-1]["projected_cash_position"]

    saved = db_session.scalars(
        select(BaselineForecast).where(BaselineForecast.business_id == business.id)
    ).all()
    assert len(saved) == 1
    assert saved[0].period == period
    assert saved[0].projected_cash_position == Decimal(body["projected_cash_position"])


@pytest.mark.parametrize("period", [30, 60, 90])
def test_straight_line_generator_projects_the_90_day_average(period, db_session):
    _, business, now = _make_forecastable_business(db_session)

    response = CashFlowForecastService(
        db_session, baseline_generator=BaselineForecastGenerator()
    ).generate_or_update_baseline(business.id, period)

    assert response.method == "straight_line"
    assert response.daily_projections[0].projected_cash_position == Decimal("1000")
    assert response.projected_cash_position == Decimal(1000 - period)
    assert response.daily_projections[-1].date == now.date() + dt.timedelta(days=period)


def test_prepared_daily_flows_follow_plaid_signs_and_keep_a_year_at_most(
    db_session,
):
    _, business, now = _make_forecastable_business(
        db_session,
        transactions=(
            (40, 0),  # money out today
            (-25, 0),  # money in today
            (-100, 10),
            (15, 120),  # older than 90 days: model history only
            (999, 400),  # older than a year: not fetched
        ),
    )

    data = CashFlowForecastService(db_session).prepare_data(business.id)

    assert data.as_of_date == now.date()
    assert len(data.daily_inflow) == len(data.daily_outflow) == 121
    assert data.daily_outflow[-1] == Decimal("40")
    assert data.daily_inflow[-1] == Decimal("25")
    assert data.daily_inflow[-11] == Decimal("100")
    assert data.daily_outflow[0] == Decimal("15")
    assert sum(data.daily_outflow) == Decimal("55")
    # The straight line still uses only the last 90 days: (25 + 100 - 40) / 90.
    assert data.average_daily_net_cash_flow == Decimal("85") / Decimal("90")


def test_quiet_history_is_padded_to_90_days(db_session):
    _, business, _ = _make_forecastable_business(db_session, transactions=((5, 3),))

    data = CashFlowForecastService(db_session).prepare_data(business.id)

    assert len(data.daily_inflow) == 90
