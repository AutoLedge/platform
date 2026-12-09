"""LightGBM daily cash-path forecaster (model v2).

One global gradient-boosted tree model predicts how a business's cash balance
will change 1, 2, 3, 5, 7, 10, 14, 21, 30, 45, 60, 75 and 90 days ahead. The
daily path in between is linearly interpolated. Every money feature is divided
by the business's average daily gross cash movement, so the same model serves
businesses of any size. Features use only data up to and including `as_of`.

The model was trained on the public Berka (PKDD'99) Czech bank dataset and
checked against a real small business's Chapter 11 monthly operating reports,
using chronological backtests in which it beat both a flat-balance forecast and
the earlier straight-line forecast.
"""

from __future__ import annotations

import calendar
import datetime as dt
import gzip
import math
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

import lightgbm as lgb
import numpy as np

MODEL_VERSION = "lightgbm-cash-path-v2"
MODEL_FILE = "cash_path_lgbm_v2.txt.gz"
HORIZONS = (1, 2, 3, 5, 7, 10, 14, 21, 30, 45, 60, 75, 90)
MAX_HORIZON = HORIZONS[-1]
MIN_HISTORY_DAYS = 60
MAX_HISTORY_DAYS = 365
FEATURES = (
    "B",
    "netw",
    "inw",
    "outw",
    "net7",
    "in7",
    "out7",
    "net14",
    "in14",
    "out14",
    "net30",
    "in30",
    "out30",
    "std",
    "meanbal",
    "minbal",
    "maxbal",
    "meanbal30",
    "app",
    "snaive1",
    "snaive_avg",
    "net60",
    "net180",
    "net365",
    "h",
    "hist",
    "dom",
    "month",
    "app_per_day",
)
_SCALED = FEATURES[:24]
_RELATIVE_TO_BALANCE = ("meanbal", "minbal", "maxbal", "meanbal30")


def _months_before(day: dt.date, months: int) -> dt.date:
    """Same day `months` earlier, clipped to the month's last day."""
    total = day.year * 12 + (day.month - 1) - months
    year, month = divmod(total, 12)
    month += 1
    return dt.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True)
class DailyCashHistory:
    """Consecutive daily cash movements ending on `as_of` (inclusive)."""

    as_of: dt.date
    inflow: np.ndarray  # money in per day, >= 0
    outflow: np.ndarray  # money out per day, >= 0
    current_balance: float  # balance at the end of `as_of`

    def __post_init__(self) -> None:
        if self.inflow.shape != self.outflow.shape or self.inflow.ndim != 1:
            raise ValueError("inflow and outflow must be 1-D arrays of equal length")

    @property
    def days(self) -> int:
        return int(self.inflow.shape[0])


def build_features(history: DailyCashHistory) -> tuple[np.ndarray, float]:
    """Feature rows (one per horizon, in model column order) and the money scale."""
    t = history.days
    if t < MIN_HISTORY_DAYS:
        raise ValueError(f"at least {MIN_HISTORY_DAYS} days of history are required")
    inflow = history.inflow.astype(float)
    outflow = history.outflow.astype(float)
    net = inflow - outflow
    # Balance at the end of each day, rebuilt backwards from today's balance.
    bal = history.current_balance - np.concatenate(
        [np.cumsum(net[::-1])[::-1][1:], [0.0]]
    )

    def cum(x: np.ndarray) -> np.ndarray:
        return np.concatenate([[0.0], np.cumsum(x)])

    c, ci, co, c2 = cum(net), cum(inflow), cum(outflow), cum(net**2)
    hist = t
    w = min(hist, 90)
    a = t - w
    f: dict[str, float] = {}
    f["B"] = bal[t - 1]
    scale = (ci[t] - ci[a] + co[t] - co[a]) / w + 1.0
    f["netw"], f["inw"], f["outw"] = c[t] - c[a], ci[t] - ci[a], co[t] - co[a]
    for k in (7, 14, 30):
        s = max(t - k, 0)
        f[f"net{k}"], f[f"in{k}"], f[f"out{k}"] = (
            c[t] - c[s],
            ci[t] - ci[s],
            co[t] - co[s],
        )
    for k in (60, 180, 365):
        f[f"net{k}"] = c[t] - c[t - k] if hist >= k else math.nan
    mean = f["netw"] / w
    f["std"] = math.sqrt(max((c2[t] - c2[a]) / w - mean**2, 0.0))
    window = bal[max(0, t - 90) : t]
    f["meanbal"], f["minbal"], f["maxbal"] = window.mean(), window.min(), window.max()
    f["meanbal30"] = window[-30:].mean()

    origin = history.as_of + dt.timedelta(days=1)  # first forecast day
    first_day = history.as_of - dt.timedelta(days=t - 1)
    rows = []
    for h in HORIZONS:
        g = dict(f)
        g["app"] = f["netw"] / w * h
        same_window = []
        for k in (1, 2, 3):
            start_day = _months_before(origin, math.ceil(h / 31) * k)
            i = (start_day - first_day).days
            if i < 0 or i + h > t:
                same_window.append(math.nan)
            else:
                same_window.append(c[i + h] - c[i])
        g["snaive1"] = same_window[0]
        valid = [v for v in same_window if not math.isnan(v)]
        g["snaive_avg"] = float(np.mean(valid)) if valid else math.nan
        row = [g[name] / scale for name in _SCALED]
        b = row[0]
        for name in _RELATIVE_TO_BALANCE:
            row[_SCALED.index(name)] -= b
        app_scaled = row[_SCALED.index("app")]
        row += [
            h,
            min(hist, MAX_HISTORY_DAYS),
            origin.day,
            origin.month,
            app_scaled / h,
        ]
        rows.append(row)
    return np.asarray(rows, dtype=float), scale


@lru_cache(maxsize=1)
def load_booster() -> lgb.Booster:
    data = resources.files(__package__).joinpath(MODEL_FILE).read_bytes()
    booster = lgb.Booster(model_str=gzip.decompress(data).decode())
    if tuple(booster.feature_name()) != FEATURES:
        raise RuntimeError("Forecast model features do not match the feature builder")
    return booster


def predict_balance_changes(
    history: DailyCashHistory, days: int = MAX_HORIZON
) -> list[float]:
    """Predicted change in balance for day 0..days after `as_of` (day 0 is 0)."""
    if not 1 <= days <= MAX_HORIZON:
        raise ValueError(f"days must be between 1 and {MAX_HORIZON}")
    features, scale = build_features(history)
    changes = load_booster().predict(features) * scale
    grid = np.arange(0, days + 1)
    return np.interp(grid, (0, *HORIZONS), np.concatenate([[0.0], changes])).tolist()
