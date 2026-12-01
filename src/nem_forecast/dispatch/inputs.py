"""Inputs to the dispatch model: prepared numpy arrays, no pandas/file concerns."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
import pandas as pd


@dataclass
class DispatchInputs:
    """Prepared data for one run.

    Index conventions: regions and intervals (labelled by interval end) are positions in
    `regions` and `intervals`; units are positions in `duids`; bands 0..9 stand for bands 1..10.

    Band columns are the offered bands only (zero-volume bands are dropped). Column k is unit
    `band_g[k]`, band `band_b[k]`, interval `band_t[k]`, with offered volume `band_q[k]` (MW)
    and offer price `band_c[k]` ($/MWh).
    """

    regions: tuple[str, ...]
    intervals: pd.DatetimeIndex
    duids: tuple[str, ...]
    unit_region: np.ndarray  # region index of each unit
    demand: np.ndarray  # net demand in MW, shape (regions, intervals)
    band_g: np.ndarray
    band_b: np.ndarray
    band_t: np.ndarray
    band_q: np.ndarray
    band_c: np.ndarray
    V: float
    floor: float
    delta: float
    include_delta_in_objective: bool

    @property
    def n_regions(self) -> int:
        return len(self.regions)

    @property
    def n_intervals(self) -> int:
        return len(self.intervals)

    @property
    def n_bands_cols(self) -> int:
        return len(self.band_q)

    @cached_property
    def band_keys(self) -> list[tuple[str, int, int]]:
        """Key of every band column: (unit DUID, band 1-10, interval position).

        Same order as band_q / band_c, so band_keys[k] is the key of column k.
        """
        duids = self.duids
        return list(zip(
            (duids[g] for g in self.band_g.tolist()),
            (self.band_b + 1).tolist(),
            self.band_t.tolist(),
            strict=True,
        ))
