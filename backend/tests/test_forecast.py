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
from tests.factories import (
    make_business,
    make_financial_account,
    make_transaction,
    make_user,
)


def _make_forecastable_business(db_session, *, transactions=((45, 1), (45, 89))):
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
            (40, 0),
            (-25, 0),
            (-100, 10),
            (15, 120),
            (999, 400),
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
    assert data.average_daily_net_cash_flow == Decimal("85") / Decimal("90")


def test_quiet_days_in_the_90_day_window_are_padded(db_session):
    _, business, _ = _make_forecastable_business(
        db_session, transactions=((5, 3), (7, 89))
    )

    data = CashFlowForecastService(db_session).prepare_data(business.id)

    assert len(data.daily_inflow) == len(data.daily_outflow) == 90
    assert data.daily_outflow[0] == Decimal("7")
    assert data.daily_outflow[-4] == Decimal("5")
    assert sum(data.daily_outflow) == Decimal("12")
    assert sum(data.daily_inflow) == Decimal("0")


def _count_baselines(db_session, business_id):
    return len(
        db_session.scalars(
            select(BaselineForecast).where(BaselineForecast.business_id == business_id)
        ).all()
    )


def _cash_account(db_session, business):
    return db_session.scalars(
        select(FinancialAccount).where(FinancialAccount.business_id == business.id)
    ).one()


def _plaid_item(db_session, business):
    return db_session.scalars(
        select(PlaidItem).where(PlaidItem.business_id == business.id)
    ).one()


def test_get_forecast_rejects_an_unsupported_period(client, db_session, headers_for):
    user, business, _ = _make_forecastable_business(db_session)
    db_session.commit()

    response = client.get(
        f"/businesses/{business.id}/forecast?period=45", headers=headers_for(user)
    )

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "FORECAST_PERIOD_UNSUPPORTED"
    assert _count_baselines(db_session, business.id) == 0


def test_get_forecast_hides_another_users_business(client, db_session, headers_for):
    _, business, _ = _make_forecastable_business(db_session)
    outsider = make_user(db_session)
    make_business(db_session, outsider, name="Outsider Co")
    db_session.commit()

    response = client.get(
        f"/businesses/{business.id}/forecast?period=30", headers=headers_for(outsider)
    )

    assert response.status_code == 404, response.text
    assert _count_baselines(db_session, business.id) == 0


def _history_incomplete(db_session, business, now):
    _plaid_item(db_session, business).history_complete = False


def _needs_attention(db_session, business, now):
    _plaid_item(db_session, business).needs_update_reason = "ITEM_LOGIN_REQUIRED"


def _sync_stale(db_session, business, now):
    _plaid_item(db_session, business).last_synced_at = now - dt.timedelta(hours=49)


def _account_without_item(db_session, business, now):
    make_financial_account(
        db_session, business, current_balance=Decimal("50.00"), balance_as_of=now
    )


def _balance_stale(db_session, business, now):
    _cash_account(db_session, business).balance_as_of = now - dt.timedelta(hours=49)


def _balance_missing(db_session, business, now):
    _cash_account(db_session, business).current_balance = None


def _mixed_currencies(db_session, business, now):
    make_financial_account(
        db_session,
        business,
        _plaid_item(db_session, business),
        currency="USD",
        current_balance=Decimal("500.00"),
        balance_as_of=now,
    )


def _only_credit_account(db_session, business, now):
    _cash_account(db_session, business).type = "credit"


def _history_starts(days_ago):
    def setup(db_session, business, now):
        for txn in db_session.scalars(
            select(Transaction).where(Transaction.business_id == business.id)
        ):
            txn.date = max(txn.date, now.date() - dt.timedelta(days=days_ago))

    return setup


@pytest.mark.parametrize(
    ("setup", "code"),
    [
        (_history_incomplete, "FORECAST_HISTORY_INCOMPLETE"),
        (_needs_attention, "FORECAST_SYNC_NEEDS_ATTENTION"),
        (_sync_stale, "FORECAST_SYNC_STALE"),
        (_account_without_item, "FORECAST_SYNC_INCOMPLETE"),
        (_balance_stale, "FORECAST_BALANCE_STALE"),
        (_balance_missing, "FORECAST_BALANCE_MISSING"),
        (_mixed_currencies, "FORECAST_CURRENCY_UNSUPPORTED"),
        (_only_credit_account, "FORECAST_NO_CASH_ACCOUNTS"),
        (_history_starts(30), "FORECAST_HISTORY_INSUFFICIENT"),
        (_history_starts(88), "FORECAST_HISTORY_INSUFFICIENT"),
    ],
)
def test_get_forecast_refuses_data_that_fails_requirements(
    setup, code, client, db_session, headers_for
):
    user, business, now = _make_forecastable_business(db_session)
    setup(db_session, business, now)
    db_session.flush()
    db_session.commit()

    response = client.get(
        f"/businesses/{business.id}/forecast?period=30", headers=headers_for(user)
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == code
    assert _count_baselines(db_session, business.id) == 0


def test_get_forecast_needs_a_cash_account(client, db_session, headers_for):
    user = make_user(db_session)
    business = make_business(db_session, user)
    db_session.commit()

    response = client.get(
        f"/businesses/{business.id}/forecast?period=30", headers=headers_for(user)
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "FORECAST_NO_CASH_ACCOUNTS"
    assert _count_baselines(db_session, business.id) == 0


@pytest.mark.parametrize("days_apart", [0, 2])
def test_internal_transfers_between_cash_accounts_are_excluded(days_apart, db_session):
    _, business, now = _make_forecastable_business(
        db_session, transactions=((90, 1), (-40, 5), (25, 30), (10, 89))
    )
    chequing = _cash_account(db_session, business)
    savings = make_financial_account(
        db_session,
        business,
        _plaid_item(db_session, business),
        name="Test Savings",
        current_balance=Decimal("200.00"),
        balance_as_of=now,
    )
    service = CashFlowForecastService(db_session)
    before = service.prepare_data(business.id)

    make_transaction(
        db_session,
        chequing,
        amount=Decimal("500.00"),
        date=now.date() - dt.timedelta(days=10),
        category="TRANSFER_OUT_ACCOUNT_TRANSFER",
    )
    make_transaction(
        db_session,
        savings,
        amount=Decimal("-500.00"),
        date=now.date() - dt.timedelta(days=10 - days_apart),
        category="TRANSFER_IN_ACCOUNT_TRANSFER",
    )
    after = service.prepare_data(business.id)

    assert after.daily_inflow == before.daily_inflow
    assert after.daily_outflow == before.daily_outflow
    assert after.average_daily_net_cash_flow == before.average_daily_net_cash_flow
