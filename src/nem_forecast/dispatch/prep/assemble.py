"""Read inputs through a Loader, validate, and assemble DispatchInputs."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from nem_forecast.dispatch import schemas
from nem_forecast.dispatch.config import DispatchConfig
from nem_forecast.dispatch.inputs import DispatchInputs
from nem_forecast.dispatch.io.loader import Loader
from nem_forecast.dispatch.prep import bands, time, validate

log = logging.getLogger(__name__)


def _effective_register(reg: pd.DataFrame, cfg: DispatchConfig) -> pd.DataFrame:
    """Pick, per DUID, the register version effective at the run start (latest effective <= start).

    Warns if a newer version becomes effective inside the run window (Pmax and mlf are held
    constant over the run in step 1).
    """
    day = cfg.start.normalize()
    reg = reg.sort_values(["DUID", "DUDETAIL_EFFECTIVEDATE"])
    later = reg[(reg["DUDETAIL_EFFECTIVEDATE"] > day) & (reg["DUDETAIL_EFFECTIVEDATE"] <= cfg.end)]
    if len(later):
        log.warning("register versions effective inside the run are ignored: %s",
                    later["DUID"].tolist())
    cur = reg[reg["DUDETAIL_EFFECTIVEDATE"] <= day]
    return cur.groupby("DUID", sort=False).tail(1)


def _demand_matrix(
    demand: pd.DataFrame, grid: pd.DatetimeIndex, regions: tuple[str, ...]
) -> np.ndarray:
    """Net demand (MW) as a (regions, intervals) array in the order of `regions` and `grid`."""
    return np.vstack(
        [
            demand[demand["region"] == r].set_index("interval_end").loc[grid, "mw"].to_numpy()
            for r in regions
        ]
    )


def _checked_tables(
    loader: Loader, grid: pd.DatetimeIndex, cfg: DispatchConfig
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load and check the three input tables, raising one InputError for all problems found.

    Returns bid profiles and register rows for the run's units, and half-hour demand for the run.
    """
    reg = loader.load_unit_register()
    prof = loader.load_bid_profiles()
    dem5 = loader.load_demand()

    # Only rows this run uses are checked, so unrelated rows cannot block it. Demand rows with
    # an unreadable timestamp are kept so they get reported.
    problems = validate.check_profile_file(prof)
    if "REGION" in prof.columns:
        skipped = sorted(set(prof["REGION"].dropna()) - set(cfg.regions))
        if skipped:
            log.info("ignoring profiles in regions outside R: %s", skipped)
        prof = prof[prof["REGION"].isin(cfg.regions)]
    if "DUID" in prof.columns and "DUID" in reg.columns:
        reg = reg[reg["DUID"].isin(prof["DUID"])]
    end = dem5["interval_end"]
    in_run = (end > grid[0] - pd.Timedelta(time.HALF_HOUR)) & (end <= grid[-1])
    dem5 = dem5[in_run | end.isna()]

    prof, prof_bad = schemas.validate_table(
        prof, schemas.bid_profile_schema(cfg.floor, cfg.V), "bid profiles", ["DUID"]
    )
    reg, reg_bad = schemas.validate_table(
        reg, schemas.unit_register_schema(cfg.use_mlf), "unit register", ["DUID"]
    )
    dem5, dem_bad = schemas.validate_table(
        dem5, schemas.demand_schema(), "demand", ["region", "interval_end"]
    )
    problems += prof_bad + reg_bad + dem_bad
    if {"DUID", "REGION"} <= set(prof.columns) & set(reg.columns):
        problems += validate.check_units(prof, reg, cfg)
    dem = None
    if not dem_bad:
        dem = time.five_to_thirty(dem5, "region", "mw")
        problems += validate.check_demand(dem, grid, cfg)
    validate.raise_if(problems)
    return prof, reg, dem


def build_inputs(loader: Loader, cfg: DispatchConfig) -> DispatchInputs:
    """Load, check and prepare everything the model needs (band volumes, offer prices, demand,
    index arrays)."""
    grid = time.interval_grid(cfg.start, cfg.end)
    prof, reg_all, dem = _checked_tables(loader, grid, cfg)

    # Units: coal units in the run's regions, ordered by region then DUID.
    order = {r: i for i, r in enumerate(cfg.regions)}
    prof = prof.assign(_r=prof["REGION"].map(order))
    prof = prof.sort_values(["_r", "DUID"]).reset_index(drop=True)
    duids = tuple(prof["DUID"])
    reg = _effective_register(reg_all, cfg).set_index("DUID").loc[list(duids)]

    n_g, n_t = len(duids), len(grid)
    pmax = reg["MAXCAPACITY"].to_numpy(dtype=float)
    mlf = reg["MLF"].to_numpy(dtype=float) if cfg.use_mlf else np.ones(n_g)
    validate.warn_capacity_mismatch(prof, pmax, prof["MAXCAPACITY"].to_numpy(dtype=float))

    days, day_idx = time.trading_day_index(grid)
    price_gb = prof[schemas.PRICE_COLS].to_numpy(dtype=float)
    avail_gb = prof[schemas.AVAIL_COLS].to_numpy(dtype=float)
    pi = bands.broadcast_profile(price_gb, len(days))  # offer price per unit, band and trading day
    # historical band volume per unit, band and interval (time-invariant profile)
    qhat = bands.broadcast_profile(avail_gb, n_t)
    # in-service flag per unit and interval: PLACEHOLDER (no data, all in service)
    a = np.ones((n_g, n_t))
    validate.raise_if(validate.check_priced(pi, a, duids, days))

    share = bands.band_shares(qhat, duids, cfg.never_offered_rule)
    q = bands.band_quantities(cfg.availability_mode, a, pmax, qhat, share)
    c = bands.offer_costs(pi, mlf, day_idx, cfg.use_mlf, cfg.floor)
    g, b, t, q_nz, c_nz = bands.nonzero_columns(q, c)
    log.info("band columns: %d kept of %d (q == 0 dropped)", len(q_nz), q.size)

    return DispatchInputs(
        regions=cfg.regions,
        intervals=grid,
        duids=duids,
        unit_region=prof["_r"].to_numpy(dtype=int),
        demand=_demand_matrix(dem, grid, cfg.regions),
        band_g=g,
        band_b=b,
        band_t=t,
        band_q=q_nz,
        band_c=c_nz,
        V=cfg.V,
        floor=cfg.floor,
        delta=cfg.delta,
        include_delta_in_objective=cfg.include_delta_in_objective,
    )
