import datetime as dt
from decimal import Decimal

from sqlalchemy import select

from autoledge.models import (
    BaselineForecast,
    FinancialAccount,
    PlaidEnvironment,
    PlaidItem,
    Transaction,
)
from tests.factories import make_business, make_user


def test_get_forecast_persists_baseline_for_supported_period(
    client, db_session, headers_for
):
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
    db_session.add(
        Transaction(
            business_id=business.id,
            account_id=account.id,
            plaid_transaction_id="test-transaction-forecast",
            amount=Decimal("90.00"),
            currency="CAD",
            date=now.date() - dt.timedelta(days=1),
            pending=False,
            description="Test expense",
            merchant_name="Test Merchant",
        )
    )
    db_session.flush()

    response = client.get(
        f"/businesses/{business.id}/forecast?period=30",
        headers=headers_for(user),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == 30
    assert body["projected_cash_position"] == "970.0000"
    assert body["currency"] == "CAD"

    saved = db_session.scalars(
        select(BaselineForecast).where(BaselineForecast.business_id == business.id)
    ).all()
    assert len(saved) == 1
    assert saved[0].period == 30
