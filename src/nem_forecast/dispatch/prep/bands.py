"""Offered band volumes (MW) and offer prices ($/MWh) per unit, band and interval.

Array conventions: axes are (unit, band, interval); bands 0..9 stand for bands 1..10.
"""

from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger(__name__)


def broadcast_profile(values_gb: np.ndarray, n_last: int) -> np.ndarray:
    """Repeat a time-invariant (unit, band) profile along a new last axis (intervals or days)."""
    return np.repeat(values_gb[:, :, None], n_last, axis=2)


def band_shares(
    qhat: np.ndarray, duids: tuple[str, ...], never_offered_rule: str
) -> np.ndarray:
    """Each band's share of the unit's total offered volume, per interval.

    If a unit offers nothing in an interval, its mean share over the intervals where it did
    offer is used. A unit that never offers anything gets zero share in every band (with a
    warning), or raises if never_offered_rule == "error".
    """
    total = qhat.sum(axis=1)  # total offered volume per unit and interval
    pos = total > 0
    safe = np.where(pos, total, 1.0)
    frac = np.where(pos[:, None, :], qhat / safe[:, None, :], 0.0)
    n_pos = pos.sum(axis=1)  # number of intervals with offered volume, per unit
    share_bar = frac.sum(axis=2) / np.maximum(n_pos, 1)[:, None]  # mean share per unit and band
    never = np.flatnonzero(n_pos == 0)
    if never.size:
        names = [duids[g] for g in never]
        if never_offered_rule == "error":
            raise ValueError(f"units never offered anything in the run: {names}")
        log.warning("units with no offered volume in the run get zero quantity: %s", names)
    return np.where(pos[:, None, :], frac, share_bar[:, :, None])


def band_quantities(
    mode: str,
    a: np.ndarray,
    pmax: np.ndarray,
    qhat: np.ndarray,
    share: np.ndarray,
) -> np.ndarray:
    """Offered volume (MW) per unit, band and interval, zero when the unit is out of service.

    full:       max capacity times the band's share of the unit's offered volume
    historical: the volume the unit actually offered in that band
    """
    if mode == "full":
        return a[:, None, :] * pmax[:, None, None] * share
    if mode == "historical":
        return a[:, None, :] * qhat
    raise ValueError(f"unknown availability_mode {mode!r}")


def offer_costs(
    pi: np.ndarray, mlf: np.ndarray, day_idx: np.ndarray, use_mlf: bool, floor: float
) -> np.ndarray:
    """Offer price ($/MWh) per unit, band and interval, referred to the regional node.

    The band price for the interval's trading day is divided by the unit's loss factor and
    clamped at the price floor. The clamp is required: a floor bid divided by a loss factor
    below 1 would otherwise fall below the floor and the LP would over-dispatch it and dump
    the excess through surplus at a profit. The loss factor is 1 when use_mlf is false.
    """
    price = pi[:, :, day_idx]  # price per unit, band and interval
    if use_mlf:
        price = price / mlf[:, None, None]
    return np.maximum(price, floor)


def nonzero_columns(
    q: np.ndarray, c: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Drop bands with zero offered volume. Returns flat, equal-length arrays of unit, band,
    interval, offered volume and offer price."""
    g, b, t = np.nonzero(q > 0)
    return g, b, t, q[g, b, t], c[g, b, t]
