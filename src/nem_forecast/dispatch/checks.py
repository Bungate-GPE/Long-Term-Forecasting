"""Post-solve checks: is the dispatch solution correct for the inputs it was given?

Works only from DispatchInputs and DispatchResults. Must not import the model, constraints or
solver, so that a mistake in the formulation cannot also hide itself here. Whether the inputs
themselves are right is out of scope (see prep/validate.py).

Extension point: write a function `CheckData -> Outcome` and add a `Check` entry to CHECKS.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from nem_forecast.dispatch.inputs import DispatchInputs
from nem_forecast.dispatch.outputs import PRICE_TOL, DispatchResults

MW_TOL = 1e-4  # MW tolerance on volumes and on the energy balance
MAX_LISTED = 20  # failures listed per check in the text report (all are kept on the result)

ERROR = "error"  # the solution is wrong: raise_if_failed raises
WARNING = "warning"  # the solution is valid but suspicious: reported only


class CheckError(RuntimeError):
    """The solution failed at least one check of severity "error"."""


@dataclass(frozen=True)
class CheckData:
    """Inputs and solution as aligned arrays.

    Band arrays have one entry per offered band column (same order as DispatchInputs.band_*).
    Region arrays have shape (regions, intervals).
    """

    inputs: DispatchInputs
    p: np.ndarray  # dispatch per band column, MW
    q: np.ndarray  # offered volume per band column, MW
    c: np.ndarray  # offer price per band column, $/MWh
    g: np.ndarray  # unit index per band column
    r: np.ndarray  # region index per band column
    t: np.ndarray  # interval index per band column
    price: np.ndarray  # spot price, $/MWh
    unserved: np.ndarray  # MW
    surplus: np.ndarray  # MW

    @classmethod
    def build(cls, inputs: DispatchInputs, results: DispatchResults) -> CheckData:
        """Line results up with the inputs. Relies on the row order set by parse_outputs."""
        if results.band is None:
            raise ValueError("solution checks need band results (parse_outputs with_band=True)")
        if len(results.band) != inputs.n_bands_cols:
            raise ValueError(
                f"{len(results.band)} band results for {inputs.n_bands_cols} offered bands"
            )
        shape = (inputs.n_regions, inputs.n_intervals)

        def by_region(col: str) -> np.ndarray:
            return results.region[col].to_numpy(dtype=float).reshape(shape)

        return cls(
            inputs=inputs,
            p=results.band["mw"].to_numpy(dtype=float),
            q=inputs.band_q,
            c=inputs.band_c,
            g=inputs.band_g,
            r=inputs.unit_region[inputs.band_g],
            t=inputs.band_t,
            price=by_region("price"),
            unserved=by_region("unserved_mw"),
            surplus=by_region("surplus_mw"),
        )

    @property
    def band_price(self) -> np.ndarray:
        """Spot price seen by each band column."""
        return self.price[self.r, self.t]

    def band_label(self, k: int) -> str:
        return f"{self.inputs.duids[self.g[k]]} band {self.inputs.band_b[k] + 1}"

    def when(self, t: int) -> str:
        return f"{self.inputs.intervals[t]:%Y-%m-%d %H:%M}"


@dataclass(frozen=True)
class Outcome:
    """What a check function returns: how many items it tested and a message per failure."""

    n_tested: int
    failures: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Check:
    """A named check. `severity` is ERROR or WARNING."""

    name: str
    func: Callable[[CheckData], Outcome]
    severity: str = ERROR

    def __post_init__(self) -> None:
        if self.severity not in (ERROR, WARNING):
            raise ValueError(f"check {self.name}: unknown severity {self.severity!r}")


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one check."""

    name: str
    severity: str
    n_tested: int
    failures: list[str]

    @property
    def passed(self) -> bool:
        return not self.failures


@dataclass(frozen=True)
class CheckReport:
    """Results of every check that was run."""

    results: list[CheckResult]

    @property
    def failed(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed]

    def headline(self) -> str:
        n, bad = len(self.results), len(self.failed)
        return f"solution checks: {n} run, {n - bad} passed, {bad} failed"

    def summary(self) -> str:
        """Headline, one line per check, and the failures listed under each failed check."""
        lines = [self.headline()]
        for r in self.results:
            if r.passed:
                lines.append(f"  PASS  {r.name:<22} {r.n_tested} tested")
                continue
            lines.append(
                f"  FAIL  {r.name:<22} {r.n_tested} tested, {len(r.failures)} failures"
                f" [{r.severity}]"
            )
            lines += [f"          {msg}" for msg in r.failures[:MAX_LISTED]]
            if len(r.failures) > MAX_LISTED:
                lines.append(f"          ... and {len(r.failures) - MAX_LISTED} more")
        return "\n".join(lines)

    def raise_if_failed(self) -> None:
        """Raise CheckError if any check of severity "error" failed."""
        names = [r.name for r in self.failed if r.severity == ERROR]
        if names:
            raise CheckError(f"solution failed checks: {', '.join(names)}")


# --- Physical checks ---------------------------------------------------------------------------
# Conditions are written as "not ok" so that a NaN counts as a failure.


def _region_failures(d: CheckData, bad: np.ndarray, text: Callable[[int, int], str]) -> list[str]:
    """One message per flagged (region, interval)."""
    return [
        f"{d.inputs.regions[r]}, {d.when(t)}: {text(r, t)}" for r, t in np.argwhere(bad).tolist()
    ]


def _band_failures(d: CheckData, bad: np.ndarray, text: Callable[[int], str]) -> list[str]:
    """One message per flagged band column."""
    return [
        f"{d.band_label(k)}, {d.when(d.t[k])}: {text(k)}" for k in np.flatnonzero(bad).tolist()
    ]


def values_finite(d: CheckData) -> Outcome:
    """Every dispatch, price, unserved and surplus value is present and finite."""
    failures = _band_failures(d, ~np.isfinite(d.p), lambda k: f"dispatch is {d.p[k]}")
    n = d.p.size
    for name, x in (("price", d.price), ("unserved", d.unserved), ("surplus", d.surplus)):
        failures += _region_failures(
            d, ~np.isfinite(x), lambda r, t, name=name, x=x: f"{name} is {x[r, t]}"
        )
        n += x.size
    return Outcome(n, failures)


def energy_balance(d: CheckData) -> Outcome:
    """Dispatch + unserved - surplus = net demand in every region and interval."""
    demand = d.inputs.demand
    dispatch = np.bincount(
        d.r * demand.shape[1] + d.t, weights=d.p, minlength=demand.size
    ).reshape(demand.shape)
    supplied = dispatch + d.unserved - d.surplus
    bad = ~(np.abs(supplied - demand) <= MW_TOL)
    return Outcome(demand.size, _region_failures(
        d, bad, lambda r, t: f"supplied {supplied[r, t]:.4f} MW, net demand {demand[r, t]:.4f} MW"
    ))


def band_limits(d: CheckData) -> Outcome:
    """Each band is dispatched between zero and its offered volume."""
    bad = ~((d.p >= -MW_TOL) & (d.p <= d.q + MW_TOL))
    return Outcome(d.p.size, _band_failures(
        d, bad, lambda k: f"dispatched {d.p[k]:.4f} MW, offered {d.q[k]:.4f} MW"
    ))


def slack_non_negative(d: CheckData) -> Outcome:
    """Unserved energy and surplus are not negative."""
    failures = []
    for name, x in (("unserved", d.unserved), ("surplus", d.surplus)):
        failures += _region_failures(
            d, ~(x >= -MW_TOL), lambda r, t, name=name, x=x: f"{name} is {x[r, t]:.4f} MW"
        )
    return Outcome(d.unserved.size + d.surplus.size, failures)


# --- Order checks ------------------------------------------------------------------------------


def _cheapest_first(d: CheckData, owner: np.ndarray) -> Outcome:
    """Within each owner and interval, no band is used while a cheaper one has spare volume.

    Compares offer prices, not band numbers: equally priced bands may fill in any order.
    `n_tested` is the number of bands used."""
    group = owner * d.inputs.n_intervals + d.t
    # Cheapest band with spare volume in each group (-1 if every band is full).
    spare = np.flatnonzero(d.q - d.p > MW_TOL)
    spare = spare[np.lexsort((d.c[spare], group[spare]))]
    groups, first = np.unique(group[spare], return_index=True)
    cheapest = np.full(int(group.max(initial=-1)) + 1, -1)
    cheapest[groups] = spare[first]

    alt = cheapest[group]
    used = d.p > MW_TOL
    bad = used & (alt >= 0) & (d.c > d.c[alt] + PRICE_TOL)

    def text(k: int) -> str:
        a = alt[k]
        return (
            f"{d.p[k]:.3f} MW used at ${d.c[k]:.2f} while {d.band_label(a)} had "
            f"{d.q[a] - d.p[a]:.3f} MW spare at ${d.c[a]:.2f}"
        )

    return Outcome(int(used.sum()), _band_failures(d, bad, text))


def band_order(d: CheckData) -> Outcome:
    """A unit's cheaper bands are full before a dearer band is used."""
    return _cheapest_first(d, d.g)


def merit_order(d: CheckData) -> Outcome:
    """Cheaper bands of all units in a region are full before a dearer band is used.

    Holds only while nothing but offer price decides dispatch. Interconnectors, ramping, minimum
    load etc. can put units out of merit; replace this check when they are added."""
    return _cheapest_first(d, d.r)


# --- Price checks ------------------------------------------------------------------------------
# Demand exactly on a band edge leaves a range of valid prices; the inequalities allow for that.
# Bands too small to tell "unused" from "full" are skipped.


def _price_check(d: CheckData, select: np.ndarray, ok: np.ndarray, rule: str) -> Outcome:
    select = select & (d.q > 2 * MW_TOL)
    price = d.band_price
    return Outcome(int(select.sum()), _band_failures(
        d, select & ~ok,
        lambda k: f"price ${price[k]:.4f} should be {rule} offer ${d.c[k]:.4f} "
        f"({d.p[k]:.3f} of {d.q[k]:.3f} MW used)",
    ))


def price_part_used_band(d: CheckData) -> Outcome:
    """A part-used band sets the price."""
    part = (d.p > MW_TOL) & (d.p < d.q - MW_TOL)
    return _price_check(d, part, np.abs(d.band_price - d.c) <= PRICE_TOL, "equal to")


def price_full_band(d: CheckData) -> Outcome:
    """The price is at or above the offer of a full band."""
    return _price_check(d, d.p >= d.q - MW_TOL, d.band_price >= d.c - PRICE_TOL, "at or above")


def price_unused_band(d: CheckData) -> Outcome:
    """The price is at or below the offer of an unused band."""
    return _price_check(d, d.p <= MW_TOL, d.band_price <= d.c + PRICE_TOL, "at or below")


CHECKS: tuple[Check, ...] = (
    Check("values_finite", values_finite),
    Check("energy_balance", energy_balance),
    Check("band_limits", band_limits),
    Check("slack_non_negative", slack_non_negative),
    Check("band_order", band_order),
    Check("merit_order", merit_order),
    Check("price_part_used_band", price_part_used_band),
    Check("price_full_band", price_full_band),
    Check("price_unused_band", price_unused_band),
)


class DispatchChecker:
    """Runs a set of checks over one solved dispatch."""

    def __init__(
        self,
        inputs: DispatchInputs,
        results: DispatchResults,
        checks: Sequence[Check] = CHECKS,
    ) -> None:
        self.data = CheckData.build(inputs, results)
        self.checks = checks

    def run(self) -> CheckReport:
        """Run every check (a failure does not stop the later ones) and collect the results."""
        results = []
        for check in self.checks:
            out = check.func(self.data)
            results.append(CheckResult(check.name, check.severity, out.n_tested, out.failures))
        return CheckReport(results)
