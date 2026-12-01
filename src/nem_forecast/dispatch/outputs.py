"""Dispatch output parser.

All dual extraction, sign-convention handling and rescaling (period weight, discount factor,
half-hour factor) happens in solve.py / here, never in the constraints.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pyomo.environ as pyo

from nem_forecast.dispatch.inputs import DispatchInputs

log = logging.getLogger(__name__)

PRICE_TOL = 1e-4  # $/MWh tolerance on the price floor/cap check


@dataclass
class DispatchResults:
    """Result tables (see the Writer interface for column definitions)."""

    region: pd.DataFrame
    unit: pd.DataFrame
    band: pd.DataFrame | None


def prices_from_duals(lam: np.ndarray, inputs: DispatchInputs) -> np.ndarray:
    """Spot price ($/MWh) from the balance duals: the dual itself if the interval length was
    dropped from the objective, otherwise the dual divided by the interval length."""
    rho = lam / inputs.delta if inputs.include_delta_in_objective else lam.copy()
    out = (rho < inputs.floor - PRICE_TOL) | (rho > inputs.V + PRICE_TOL)
    if out.any():
        log.warning(
            "%d prices outside [floor, V]; min %.3f max %.3f", out.sum(), rho.min(), rho.max()
        )
    return rho


def _values(var: pyo.Var, keys: list[tuple[str, int, int]]) -> np.ndarray:
    """Values of var[key] for each key (same order as `keys`); None means no solution loaded."""
    vals = [var[k].value for k in keys]
    if any(v is None for v in vals):
        raise RuntimeError(f"solution values missing for variable {var.name}")
    return np.asarray(vals, dtype=float)


def parse_outputs(
    model: pyo.ConcreteModel, inputs: DispatchInputs, rho: np.ndarray, with_band: bool
) -> DispatchResults:
    """Turn a solved dispatch model and the spot prices into result tables."""
    n_r, n_t, n_g = inputs.n_regions, inputs.n_intervals, len(inputs.duids)
    p = _values(model.p, inputs.band_keys)
    u = np.array([[model.u[r, t].value for t in range(n_t)] for r in inputs.regions])
    s = np.array([[model.s[r, t].value for t in range(n_t)] for r in inputs.regions])

    ends = np.tile(inputs.intervals.to_numpy(), n_r)
    region = pd.DataFrame(
        {
            "region": np.repeat(inputs.regions, n_t),
            "interval_end": ends,
            "price": rho.ravel(),
            "unserved_mw": u.ravel(),
            "surplus_mw": s.ravel(),
            "net_demand_mw": inputs.demand.ravel(),
        }
    )

    mw_gt = np.zeros((n_g, n_t))
    np.add.at(mw_gt, (inputs.band_g, inputs.band_t), p)  # sum over bands
    unit = pd.DataFrame(
        {
            "duid": np.repeat(inputs.duids, n_t),
            "region": np.repeat(np.array(inputs.regions)[inputs.unit_region], n_t),
            "interval_end": np.tile(inputs.intervals.to_numpy(), n_g),
            "mw": mw_gt.ravel(),
        }
    )

    band = None
    if with_band:
        band = pd.DataFrame(
            {
                "duid": np.array(inputs.duids)[inputs.band_g],
                "region": np.array(inputs.regions)[inputs.unit_region[inputs.band_g]],
                "interval_end": inputs.intervals.to_numpy()[inputs.band_t],
                "band": inputs.band_b + 1,
                "mw": p,
            }
        )
    return DispatchResults(region=region, unit=unit, band=band)
