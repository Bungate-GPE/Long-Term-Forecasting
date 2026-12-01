"""Interval grid, trading-day and 5-minute -> 30-minute helpers.

All timestamps are NEM time (UTC+10, no daylight saving) and labelled by interval END.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

HALF_HOUR = "30min"
TRADING_DAY_OFFSET = pd.Timedelta(hours=4, minutes=30)


def interval_grid(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    """Half-hour intervals from `start` to `end` inclusive, labelled by interval end."""
    return pd.date_range(start, end, freq=HALF_HOUR)


def trading_date(interval_end: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Trading day of each interval: (interval end - 4h30m).date().

    The interval ending 04:30 is the first of trading day d; the one ending 04:00 the next
    morning is the last.
    """
    return (interval_end - TRADING_DAY_OFFSET).normalize()


def trading_day_index(grid: pd.DatetimeIndex) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """Return (sorted unique trading days, each interval's position in them)."""
    days = trading_date(grid)
    uniq = pd.DatetimeIndex(days.unique()).sort_values()
    return uniq, uniq.get_indexer(days)


def five_to_thirty(df: pd.DataFrame, group_col: str, value_col: str) -> pd.DataFrame:
    """Average 5-minute values onto half-hour interval-ending labels.

    The six values ending at :05,:10,...,:00/:30 map to the label at the half-hour. Returns
    columns [group_col, interval_end, value_col, n_obs]; n_obs should be 6 everywhere
    (checked in validate.py).
    """
    work = df.assign(_t=df["interval_end"].dt.ceil(HALF_HOUR))
    out = (
        work.groupby([group_col, "_t"], sort=True)[value_col]
        .agg(["mean", "count"])
        .reset_index()
        .rename(columns={"_t": "interval_end", "mean": value_col, "count": "n_obs"})
    )
    return out
