"""Solve the dispatch LP with HiGHS and pull the balance duals out of the model.

Dual convention (checked on Pyomo 6.11.0 + highspy 1.16.0, for both `appsi_highs` and `highs`):
the interface loads duals into `model.dual` (a `Suffix(direction=IMPORT)`), keyed by constraint.
For an equality constraint in a MINIMISATION the value is the change in objective per unit
increase in the right-hand side: for the energy balance (dispatch + unserved - surplus = demand)
with a marginal band costing c, the dual is +c (not -c). So the dual is already the marginal
cost of one more MW of demand and no sign flip is applied. Toy check: two bands of 10 MW at
20 and 50 $/MWh with demand 12 -> dual = +50.
Rescaling by the interval length (when it is kept in the objective) happens in outputs.py.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import highspy
import numpy as np
import pyomo
import pyomo.environ as pyo
from pyomo.opt import SolverStatus, TerminationCondition

from nem_forecast.dispatch.model import DispatchModel

log = logging.getLogger(__name__)


class SolveError(RuntimeError):
    """The solver did not return a usable optimal solution."""


@dataclass
class SolveInfo:
    """Solver outcome and problem size, for run_meta.json."""

    solver_name: str
    solver_version: str
    termination: str
    objective: float
    rows: int
    columns: int
    nonzeros: int
    solve_seconds: float


def problem_size(dm: DispatchModel) -> tuple[int, int, int]:
    """(rows, columns, nonzeros): one balance row per (r,t); each column appears in one row."""
    inp = dm.inputs
    rows = inp.n_regions * inp.n_intervals
    cols = inp.n_bands_cols + 2 * rows
    return rows, cols, inp.n_bands_cols + 2 * rows


def solve_model(dm: DispatchModel) -> SolveInfo:
    """Solve and fail loudly unless the termination condition is optimal."""
    t0 = time.perf_counter()
    results = dm._create_solver().solve(dm.model, tee=False)
    elapsed = time.perf_counter() - t0
    term = results.solver.termination_condition
    if results.solver.status != SolverStatus.ok or term != TerminationCondition.optimal:
        raise SolveError(
            f"solver did not reach optimality: status={results.solver.status}, termination={term}"
        )
    rows, cols, nnz = problem_size(dm)
    return SolveInfo(
        solver_name=f"highs (via {dm.solver_config.name})",
        solver_version=f"highspy {_highs_version()}, pyomo {pyomo.version.version}",
        termination=str(term),
        objective=float(pyo.value(dm.model.obj)),
        rows=rows,
        columns=cols,
        nonzeros=nnz,
        solve_seconds=elapsed,
    )


def _highs_version() -> str:
    return highspy.Highs().version()


def extract_balance_duals(dm: DispatchModel) -> np.ndarray:
    """Energy-balance duals as a (regions, intervals) array; SolveError if any row has none."""
    model, inp = dm.model, dm.inputs
    lam = np.full((inp.n_regions, inp.n_intervals), np.nan)
    missing = []
    for i, r in enumerate(inp.regions):
        for t in range(inp.n_intervals):
            con = model.balance[r, t]
            if con in model.dual:
                lam[i, t] = model.dual[con]
            else:
                missing.append((r, t))
    if missing:
        raise SolveError(f"{len(missing)} balance rows have no dual, first: {missing[0]}")
    if not np.isfinite(lam).all():
        raise SolveError("non-finite balance duals returned by the solver")
    return lam
