"""The LightGBM cash-path model: loading, features and predictions (no database)."""

import datetime as dt
import math

import numpy as np
import pytest

from autoledge.forecasting import cash_path


def _history(days=120, *, as_of=dt.date(2026, 12, 9), balance=50_000.0, seed=0):
    rng = np.random.default_rng(seed)
    inflow = np.where(rng.random(days) < 0.3, rng.uniform(500, 5_000, days), 0.0)
    outflow = np.where(rng.random(days) < 0.6, rng.uniform(100, 2_000, days), 0.0)
    return cash_path.DailyCashHistory(
        as_of=as_of, inflow=inflow, outflow=outflow, current_balance=balance
    )


def test_model_loads_with_the_expected_features():
    booster = cash_path.load_booster()
    assert tuple(booster.feature_name()) == cash_path.FEATURES


@pytest.mark.parametrize("days", [30, 60, 90])
def test_path_starts_at_zero_and_covers_every_day(days):
    changes = cash_path.predict_balance_changes(_history(), days)

    assert len(changes) == days + 1
    assert changes[0] == 0.0
    assert all(math.isfinite(change) for change in changes)


def test_predictions_are_deterministic():
    history = _history(seed=3)
    assert cash_path.predict_balance_changes(
        history
    ) == cash_path.predict_balance_changes(history)


def test_one_feature_row_per_horizon_using_only_the_past():
    rows, scale = cash_path.build_features(_history())

    assert rows.shape == (len(cash_path.HORIZONS), len(cash_path.FEATURES))
    assert scale > 1
    horizon_column = cash_path.FEATURES.index("h")
    assert rows[:, horizon_column].tolist() == list(cash_path.HORIZONS)
    # 120 days of history: the 180- and 365-day windows are unknown, not zero.
    for name in ("net180", "net365"):
        assert np.isnan(rows[:, cash_path.FEATURES.index(name)]).all()


def test_balance_is_rebuilt_backwards_from_todays_balance():
    history = cash_path.DailyCashHistory(
        as_of=dt.date(2026, 3, 31),
        inflow=np.zeros(60),
        outflow=np.r_[np.zeros(59), [200.0]],
        current_balance=1_000.0,
    )
    rows, scale = cash_path.build_features(history)
    column = cash_path.FEATURES.index
    # Before today's 200 payment the balance was 1,200, so the 90-day maximum
    # sits 200 above today's balance (in scaled units).
    assert rows[0, column("maxbal")] * scale == pytest.approx(200.0)
    assert rows[0, column("B")] * scale == pytest.approx(1_000.0)


def test_too_little_history_is_rejected():
    with pytest.raises(ValueError):
        cash_path.predict_balance_changes(_history(days=59))


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (dt.date(2026, 3, 31), 1, dt.date(2026, 2, 28)),
        (dt.date(2026, 1, 15), 1, dt.date(2025, 12, 15)),
        (dt.date(2024, 5, 31), 3, dt.date(2024, 2, 29)),
    ],
)
def test_months_before_clips_to_the_month_end(day, months, expected):
    assert cash_path._months_before(day, months) == expected
