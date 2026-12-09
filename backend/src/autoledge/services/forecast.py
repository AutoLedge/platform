"""Prepare and generate the business's baseline cash forecast.

The default generator is the LightGBM daily cash-path model
(`autoledge.forecasting.cash_path`). The v1 straight-line generator is kept for
comparison and as a simple fallback a caller can choose explicitly.
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from autoledge.forecasting import cash_path
from autoledge.models import (
    BaselineForecast,
    FinancialAccount,
    PlaidItem,
    Transaction,
)
from autoledge.schemas.forecast import DailyForecastPoint, ForecastResponse

HISTORY_DAYS = 90
# The model also reads flows up to a year back when the bank history has them.
MODEL_HISTORY_DAYS = cash_path.MAX_HISTORY_DAYS
MONEY_STEP = Decimal("0.0001")  # the Money column scale
MAX_DATA_AGE = timedelta(hours=48)
SUPPORTED_PERIODS = frozenset({30, 60, 90})
TRANSFER_IN = "TRANSFER_IN_ACCOUNT_TRANSFER"
TRANSFER_OUT = "TRANSFER_OUT_ACCOUNT_TRANSFER"


class ForecastDataCondition(Exception):
    """A usable projection cannot be produced from the current business data."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class PreparedForecastData:
    business_id: uuid.UUID
    currency: str
    starting_cash: Decimal
    average_daily_net_cash_flow: Decimal
    history_days: int
    as_of_date: dt.date
    # Daily money in and out of the cash accounts, oldest first, ending on
    # as_of_date. Internal transfers between the cash accounts are excluded.
    daily_inflow: tuple[Decimal, ...] = ()
    daily_outflow: tuple[Decimal, ...] = ()


@dataclass(frozen=True)
class GeneratedForecast:
    baseline: BaselineForecast
    daily_projections: list[DailyForecastPoint]
    method: str


class ForecastDataPreparer:
    """Validate and normalize the account and transaction inputs for v1."""

    @staticmethod
    def _is_fresh(value: datetime | None, now: datetime) -> bool:
        if value is None:
            return False
        return timedelta(0) <= now - value <= MAX_DATA_AGE

    @staticmethod
    def _exclude_internal_cash_transfers(
        transactions: list[Transaction],
    ) -> set[uuid.UUID]:
        """Match paired Plaid account transfers between included cash accounts.

        A payment to a credit account is not paired here because credit accounts
        are outside the v1 cash-account set, so it remains a cash outflow.
        """
        outgoing = sorted(
            (
                txn
                for txn in transactions
                if (txn.category or "").upper() == TRANSFER_OUT and txn.amount > 0
            ),
            key=lambda txn: (txn.date, str(txn.id)),
        )
        incoming = [
            txn
            for txn in transactions
            if (txn.category or "").upper() == TRANSFER_IN and txn.amount < 0
        ]

        excluded: set[uuid.UUID] = set()
        used_incoming: set[uuid.UUID] = set()
        for outgoing_txn in outgoing:
            matches = [
                incoming_txn
                for incoming_txn in incoming
                if incoming_txn.id not in used_incoming
                and incoming_txn.account_id != outgoing_txn.account_id
                and abs(incoming_txn.amount) == abs(outgoing_txn.amount)
                and abs((incoming_txn.date - outgoing_txn.date).days) <= 2
            ]
            if not matches:
                continue
            incoming_txn = min(
                matches,
                key=lambda txn: (
                    abs((txn.date - outgoing_txn.date).days),
                    str(txn.id),
                ),
            )
            excluded.update({outgoing_txn.id, incoming_txn.id})
            used_incoming.add(incoming_txn.id)
        return excluded

    def check_forecast_requirements(
        self,
        accounts: list[FinancialAccount],
        items: list[PlaidItem],
        transactions: list[Transaction],
        *,
        now: datetime,
    ) -> str:
        if not accounts:
            raise ForecastDataCondition(
                "FORECAST_NO_CASH_ACCOUNTS",
                "Connect an active cash account before generating a forecast.",
            )

        if any(account.current_balance is None for account in accounts):
            raise ForecastDataCondition(
                "FORECAST_BALANCE_MISSING",
                "A current balance is unavailable for one or more cash accounts.",
            )
        if any(not self._is_fresh(account.balance_as_of, now) for account in accounts):
            raise ForecastDataCondition(
                "FORECAST_BALANCE_STALE",
                "Cash account balances must be refreshed within the last 48 hours.",
            )

        expected_item_ids = {
            account.plaid_item_id
            for account in accounts
            if account.plaid_item_id is not None
        }
        items_by_id = {item.id: item for item in items}
        if len(expected_item_ids) != len(
            {account.plaid_item_id for account in accounts}
        ):
            raise ForecastDataCondition(
                "FORECAST_SYNC_INCOMPLETE",
                "A cash account is not attached to a complete bank connection.",
            )
        if expected_item_ids != set(items_by_id):
            raise ForecastDataCondition(
                "FORECAST_SYNC_INCOMPLETE",
                "Bank connection details are unavailable for one or more "
                "cash accounts.",
            )
        if any(not item.history_complete for item in items):
            raise ForecastDataCondition(
                "FORECAST_HISTORY_INCOMPLETE",
                "Wait for the bank's historical transaction sync to complete.",
            )
        if any(item.needs_update_reason for item in items):
            raise ForecastDataCondition(
                "FORECAST_SYNC_NEEDS_ATTENTION",
                "Reconnect a bank account that needs attention before forecasting.",
            )
        if any(not self._is_fresh(item.last_synced_at, now) for item in items):
            raise ForecastDataCondition(
                "FORECAST_SYNC_STALE",
                "Bank transactions must be synced within the last 48 hours.",
            )
        if not transactions:
            raise ForecastDataCondition(
                "FORECAST_HISTORY_INSUFFICIENT",
                "At least 90 days of usable transaction history is required.",
            )

        currencies = {
            account.currency.upper() if account.currency is not None else None
            for account in accounts
        }
        if None in currencies or len(currencies) != 1:
            raise ForecastDataCondition(
                "FORECAST_CURRENCY_UNSUPPORTED",
                "Forecasting requires active cash accounts in one known currency.",
            )
        currency = next(iter(currencies))
        if any(
            txn.currency is not None and txn.currency.upper() != currency
            for txn in transactions
        ):
            raise ForecastDataCondition(
                "FORECAST_CURRENCY_UNSUPPORTED",
                "Transactions in a different currency cannot be combined "
                "in this forecast.",
            )
        return currency

    def prepare(
        self,
        accounts: list[FinancialAccount],
        items: list[PlaidItem],
        transactions: list[Transaction],
        *,
        business_id: uuid.UUID,
        now: datetime,
    ) -> PreparedForecastData:
        currency = self.check_forecast_requirements(
            accounts,
            items,
            transactions,
            now=now,
        )
        excluded_transfers = self._exclude_internal_cash_transfers(transactions)
        as_of = now.date()
        counted = [txn for txn in transactions if txn.id not in excluded_transfers]
        recent_start = as_of - dt.timedelta(days=HISTORY_DAYS - 1)
        net_movement = -sum(
            (txn.amount for txn in counted if txn.date >= recent_start),
            start=Decimal("0"),
        )
        # A completed Plaid history sync covers at least HISTORY_DAYS, so quiet
        # days before the first transaction are real zero-activity days.
        earliest = min((txn.date for txn in counted), default=as_of)
        history_start = max(
            min(earliest, recent_start),
            as_of - dt.timedelta(days=MODEL_HISTORY_DAYS - 1),
        )
        days = (as_of - history_start).days + 1
        inflow = [Decimal("0")] * days
        outflow = [Decimal("0")] * days
        for txn in counted:
            if not history_start <= txn.date <= as_of:
                continue
            index = (txn.date - history_start).days
            # Plaid: positive = money out, negative = money in.
            if txn.amount > 0:
                outflow[index] += txn.amount
            else:
                inflow[index] -= txn.amount
        return PreparedForecastData(
            business_id=business_id,
            currency=currency,
            starting_cash=sum(
                (account.current_balance for account in accounts),
                start=Decimal("0"),
            ),
            average_daily_net_cash_flow=net_movement / Decimal(HISTORY_DAYS),
            history_days=HISTORY_DAYS,
            as_of_date=as_of,
            daily_inflow=tuple(inflow),
            daily_outflow=tuple(outflow),
        )


class BaselineForecastGenerator:
    """Generate the v1 straight-line projection from average daily cash flow."""

    method = "straight_line"

    @staticmethod
    def generate(data: PreparedForecastData, period: int) -> GeneratedForecast:
        daily_projections = [
            DailyForecastPoint(
                date=data.as_of_date + timedelta(days=day),
                projected_cash_position=(
                    data.starting_cash + data.average_daily_net_cash_flow * Decimal(day)
                ),
            )
            for day in range(period + 1)
        ]
        baseline = BaselineForecast(
            business_id=data.business_id,
            period=period,
            projected_cash_position=daily_projections[-1].projected_cash_position,
            currency=data.currency,
        )
        return GeneratedForecast(
            baseline=baseline,
            daily_projections=daily_projections,
            method=BaselineForecastGenerator.method,
        )


class LightGBMForecastGenerator:
    """Project the daily cash balance with the LightGBM cash-path model."""

    method = "lightgbm"

    @staticmethod
    def generate(data: PreparedForecastData, period: int) -> GeneratedForecast:
        history = cash_path.DailyCashHistory(
            as_of=data.as_of_date,
            inflow=np.array([float(v) for v in data.daily_inflow]),
            outflow=np.array([float(v) for v in data.daily_outflow]),
            current_balance=float(data.starting_cash),
        )
        changes = cash_path.predict_balance_changes(history, period)
        daily_projections = [
            DailyForecastPoint(
                date=data.as_of_date + timedelta(days=day),
                projected_cash_position=(
                    data.starting_cash
                    + Decimal(str(change)).quantize(
                        MONEY_STEP, rounding=ROUND_HALF_EVEN
                    )
                ),
            )
            for day, change in enumerate(changes)
        ]
        baseline = BaselineForecast(
            business_id=data.business_id,
            period=period,
            projected_cash_position=daily_projections[-1].projected_cash_position,
            currency=data.currency,
        )
        return GeneratedForecast(
            baseline=baseline,
            daily_projections=daily_projections,
            method=LightGBMForecastGenerator.method,
        )


class CashFlowForecastService:
    """Orchestrate data preparation, baseline generation, and BR019 persistence."""

    def __init__(
        self,
        db: Session,
        baseline_generator: (
            LightGBMForecastGenerator | BaselineForecastGenerator | None
        ) = None,
    ) -> None:
        self.db = db
        self.data_preparer = ForecastDataPreparer()
        self.baseline_generator = baseline_generator or LightGBMForecastGenerator()

    def prepare_data(self, business_id: uuid.UUID) -> PreparedForecastData:
        now = datetime.now(UTC)
        today = now.date()
        start_date = today - dt.timedelta(days=MODEL_HISTORY_DAYS - 1)

        accounts = list(
            self.db.scalars(
                select(FinancialAccount).where(
                    FinancialAccount.business_id == business_id,
                    FinancialAccount.inactive_since.is_(None),
                    func.lower(FinancialAccount.type) == "depository",
                )
            ).all()
        )
        account_ids = [account.id for account in accounts]
        item_ids = {
            account.plaid_item_id
            for account in accounts
            if account.plaid_item_id is not None
        }
        items = (
            list(
                self.db.scalars(
                    select(PlaidItem).where(
                        PlaidItem.id.in_(item_ids),
                        PlaidItem.business_id == business_id,
                    )
                ).all()
            )
            if item_ids
            else []
        )
        transactions = (
            list(
                self.db.scalars(
                    select(Transaction).where(
                        Transaction.business_id == business_id,
                        Transaction.account_id.in_(account_ids),
                        Transaction.removed_at.is_(None),
                        Transaction.date >= start_date,
                        Transaction.date <= today,
                    )
                ).all()
            )
            if account_ids
            else []
        )
        return self.data_preparer.prepare(
            accounts,
            items,
            transactions,
            business_id=business_id,
            now=now,
        )

    def generate_or_update_baseline(
        self, business_id: uuid.UUID, period: int
    ) -> ForecastResponse:
        if period not in SUPPORTED_PERIODS:
            raise ForecastDataCondition(
                "FORECAST_PERIOD_UNSUPPORTED",
                "Choose a forecast period of 30, 60, or 90 days.",
            )

        data = self.prepare_data(business_id)
        generated = self.baseline_generator.generate(data, period)
        baseline = generated.baseline
        statement = (
            pg_insert(BaselineForecast)
            .values(
                business_id=baseline.business_id,
                period=baseline.period,
                projected_cash_position=baseline.projected_cash_position,
                currency=baseline.currency,
            )
            .on_conflict_do_update(
                index_elements=[BaselineForecast.business_id],
                set_={
                    "period": baseline.period,
                    "projected_cash_position": baseline.projected_cash_position,
                    "currency": baseline.currency,
                    "updated_at": func.now(),
                },
            )
            .returning(BaselineForecast)
        )
        stored = self.db.execute(statement).scalar_one()
        response = ForecastResponse(
            period=stored.period,
            projected_cash_position=stored.projected_cash_position,
            currency=stored.currency,
            daily_projections=generated.daily_projections,
            method=generated.method,
        )
        self.db.commit()
        return response
