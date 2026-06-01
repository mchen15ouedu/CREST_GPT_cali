"""Snow17-specific plotting helpers.

This module provides a Snow17-only wrapper around the generic event plotting
utilities, filtering event windows to the (Northern Hemisphere) snowmelt season.
"""

from __future__ import annotations

from typing import Iterable, List, Optional, Sequence, Tuple, Union

import pandas as pd

from .peak_events import _read_series
from .plotting import plot_event_windows


def _parse_months(value: Union[str, Iterable[int], None]) -> Tuple[int, ...]:
    if value is None:
        return (3, 4, 5, 6, 7)
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",") if p.strip()]
        months = []
        for p in parts:
            try:
                months.append(int(p))
            except ValueError:
                continue
        return tuple(m for m in months if 1 <= m <= 12) or (3, 4, 5, 6, 7)
    months = []
    for m in value:
        try:
            mi = int(m)
        except (TypeError, ValueError):
            continue
        if 1 <= mi <= 12:
            months.append(mi)
    return tuple(months) or (3, 4, 5, 6, 7)


def filter_windows_to_melt_season(csv_path: str,
                                 windows: Sequence[Tuple[pd.Timestamp, pd.Timestamp]],
                                 *,
                                 melt_months: Union[str, Iterable[int], None] = None,
                                 time_col: str = "Time",
                                 obs_col: str = "Observed(m^3 s^-1)") -> List[Tuple[pd.Timestamp, pd.Timestamp]]:
    """Keep only windows whose observed peak falls in melt season months.

    If observed data are missing for a window, the window midpoint is used.
    Default NH melt season months: Mar–Jul (3–7).
    """
    months = set(_parse_months(melt_months))
    if not windows:
        return []

    df = _read_series(csv_path, time_col=time_col, obs_col=obs_col)

    kept: List[Tuple[pd.Timestamp, pd.Timestamp]] = []
    for t0, t1 in windows:
        sub = df.loc[(df.index >= t0) & (df.index <= t1)]
        if not sub.empty and obs_col in sub.columns:
            try:
                peak_t = pd.Timestamp(sub[obs_col].idxmax())
            except Exception:
                peak_t = pd.Timestamp(t0) + (pd.Timestamp(t1) - pd.Timestamp(t0)) / 2
        else:
            peak_t = pd.Timestamp(t0) + (pd.Timestamp(t1) - pd.Timestamp(t0)) / 2

        if int(peak_t.month) in months:
            kept.append((t0, t1))
    return kept


def plot_event_windows_snow17(csv_path: str,
                              windows: Sequence[Tuple[pd.Timestamp, pd.Timestamp]],
                              *,
                              melt_months: Union[str, Iterable[int], None] = None,
                              time_col: str = "Time",
                              obs_col: str = "Observed(m^3 s^-1)",
                              discharge_col: str = "Discharge(m^3 s^-1)",
                              precip_col: str = "Precip(mm h^-1)",
                              temp_col: str = "Temperature (C)",
                              out_dir: Optional[str] = None,
                              rotate_xticks: int | float = 30) -> List[str]:
    """Plot event windows, but only for NH snowmelt season. Includes temperature plotting."""
    filtered = filter_windows_to_melt_season(
        csv_path,
        windows,
        melt_months=melt_months,
        time_col=time_col,
        obs_col=obs_col,
    )
    return plot_event_windows(
        csv_path,
        filtered,
        time_col=time_col,
        obs_col=obs_col,
        discharge_col=discharge_col,
        precip_col=precip_col,
        temp_col=temp_col,
        out_dir=out_dir,
        rotate_xticks=rotate_xticks,
    )


__all__ = ["plot_event_windows_snow17", "filter_windows_to_melt_season"]

