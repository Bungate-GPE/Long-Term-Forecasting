"""Pre-build input checks. Every problem is collected, then raised together as InputError."""

from __future__ import annotations

import logging
import re

import numpy as np
import pandas as pd

from nem_forecast.dispatch.config import DispatchConfig

log = logging.getLogger(__name__)

BANDS = tuple(range(1, 11))
PRICE_COLS = [f"PRICEBAND{b}" for b in BANDS]
AVAIL_COLS = [f"BANDAVAIL{b}" for b in BANDS]
PMAX_TOL = 0.01  # relative tolerance for sum(BANDAVAIL) vs MAXCAPACITY (warning only)


class InputError(ValueError):
    """Inputs are incomplete or inconsistent; the run must stop before building."""


def raise_if(problems: list[str]) -> None:
    """Raise a single InputError listing every problem found."""
    if problems:
        raise InputError(
            "input checks failed:\n  - " + "\n  - ".join(problems)
        )


def check_profiles(prof: pd.DataFrame, reg: pd.DataFrame, cfg: DispatchConfig) -> list[str]:
    """Bid-profile and unit-register checks (bands 1-10 only, finite values, consistency)."""
    p: list[str] = []
    for col in ("DUID", "REGION", *PRICE_COLS, *AVAIL_COLS):
        if col not in prof.columns:
            p.append(f"bid profiles: missing column {col}")
    for col in ("DUID", "REGION", "MAXCAPACITY", "TLF", "DUDETAIL_EFFECTIVEDATE"):
        if col not in reg.columns:
            p.append(f"unit register: missing column {col}")
    if p:
        return p
    for name, cols in (("PRICEBAND", PRICE_COLS), ("BANDAVAIL", AVAIL_COLS)):
        extra = [
            c for c in prof.columns
            if re.fullmatch(name + r"\d+", c) and c not in cols
        ]
        if extra:
            p.append(f"bid profiles: bands must be 1-10 only, found {extra}")
    sel = prof[prof["REGION"].isin(cfg.regions)]
    if sel["DUID"].duplicated().any():
        p.append(f"bid profiles: duplicate DUIDs {sorted(sel['DUID'][sel['DUID'].duplicated()])}")
    for r in cfg.regions:
        if not (sel["REGION"] == r).any():
            p.append(f"no coal units with bid profiles in region {r}")
    if sel[PRICE_COLS + AVAIL_COLS].isna().any().any():
        bad = sel.loc[sel[PRICE_COLS + AVAIL_COLS].isna().any(axis=1), "DUID"].tolist()
        p.append(f"bid profiles: missing prices/availabilities for {bad}")
        return p
    if (sel[AVAIL_COLS] < 0).any().any():
        p.append("bid profiles: negative BANDAVAIL")
    lo, hi = cfg.floor - 1e-6, cfg.V + 1e-6
    out = sel[((sel[PRICE_COLS] < lo) | (sel[PRICE_COLS] > hi)).any(axis=1)]
    if len(out):
        p.append(f"bid profiles: prices outside [floor, V] for {out['DUID'].tolist()}")
    # register
    rsel = reg[reg["DUID"].isin(sel["DUID"])]
    missing = sorted(set(sel["DUID"]) - set(rsel["DUID"]))
    if missing:
        p.append(f"unit register: no row for profiled DUIDs {missing}")
    if rsel["MAXCAPACITY"].isna().any() or (rsel["MAXCAPACITY"] <= 0).any():
        p.append("unit register: MAXCAPACITY missing or non-positive")
    if cfg.use_mlf and (
        rsel["TLF"].isna().any() or (rsel["TLF"] <= 0).any() or (rsel["TLF"] > 1.5).any()
    ):
        p.append("unit register: TLF (mlf) missing or outside (0, 1.5]")
    merged = sel.merge(rsel.drop_duplicates("DUID"), on="DUID", suffixes=("", "_reg"))
    mism = merged[merged["REGION"] != merged["REGION_reg"]]
    if len(mism):
        p.append(f"REGION differs between profile and register for {mism['DUID'].tolist()}")
    return p


def check_demand(
    demand: pd.DataFrame, grid: pd.DatetimeIndex, cfg: DispatchConfig
) -> list[str]:
    """Half-hour demand: every region x interval present, six 5-min obs each, no NaN."""
    p: list[str] = []
    for r in cfg.regions:
        d = demand[demand["region"] == r].set_index("interval_end")
        missing = grid.difference(d.index)
        if len(missing):
            p.append(f"demand {r}: {len(missing)} intervals missing, first {missing[0]}")
            continue
        d = d.loc[grid]
        if (d["n_obs"] != 6).any():
            n_bad = int((d["n_obs"] != 6).sum())
            p.append(f"demand {r}: {n_bad} intervals without exactly six 5-min values")
        if d["mw"].isna().any():
            p.append(f"demand {r}: NaN values")
    return p


def check_priced(
    pi: np.ndarray, a: np.ndarray, duids: tuple[str, ...], days: pd.DatetimeIndex
) -> list[str]:
    """Every in-service unit must be priced in every band for every trading day."""
    p: list[str] = []
    in_service = a.max(axis=1) > 0
    bad = ~np.isfinite(pi).all(axis=(1, 2)) & in_service
    if bad.any():
        names = [duids[g] for g in np.flatnonzero(bad)]
        p.append(f"in-service units not priced for all trading days: {names}")
    if pi.shape[2] != len(days):
        p.append("price array does not span every trading day in the run")
    return p


def warn_capacity_mismatch(prof: pd.DataFrame, pmax_reg: np.ndarray, pmax_prof: np.ndarray) -> None:
    """Warn where offered volume or profile MAXCAPACITY disagrees with the register capacity."""
    offered = prof[AVAIL_COLS].to_numpy().sum(axis=1)
    for name, ref in (("sum(BANDAVAIL)", offered), ("profile MAXCAPACITY", pmax_prof)):
        rel = np.abs(ref - pmax_reg) / pmax_reg
        for g in np.flatnonzero(rel > PMAX_TOL):
            log.warning(
                "%s = %.1f differs from register Pmax = %.1f for %s",
                name, ref[g], pmax_reg[g], prof["DUID"].iloc[g],
            )
