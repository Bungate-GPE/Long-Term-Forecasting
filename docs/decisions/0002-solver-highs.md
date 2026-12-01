# 0002 – Start with HiGHS; keep the solver swappable

Status: Accepted

## Context
Both phases are LPs. We want an open-source starting point and the option to assess Gurobi later.

## Decision
- Start with **HiGHS** via `highspy` and Pyomo's `appsi_highs` interface.
- Solver name and options live only in `config/base/solver.yaml`. Each model class reads them
  when it creates the solver. No other solver-specific code paths exist.
- Switching to Gurobi is a config-only change.

## Open item (TODO)
Pyomo has been moving to a newer solver interface. **The HiGHS solver name must be confirmed
against the installed Pyomo version**, including that the chosen interface loads duals into
`model.dual`. Until confirmed, `appsi_highs` in `solver.yaml` is a placeholder assumption.
Also confirm how solver options are applied for that interface (APPSI solvers may not use
`solver.options`).

## Resolution (2026-12-01)
Confirmed on Pyomo 6.11.0 + highspy 1.16.0: `appsi_highs` (and `highs`) solve via highspy and load
duals into `model.dual`. Equality duals in a minimisation are d(objective)/d(rhs), so
lambda = +marginal cost (see `dispatch/solve.py`). Options are applied with
`solver.options[key] = value` (maps to `highs_options`); verified with `presolve: off`.
`config.yaml` `highs_options` are merged over `solver.yaml` options.

## Consequences
- Dual availability is a hard requirement for any solver we adopt.
- An integration check that solves a trivial LP and reads a dual should be added once the
  environment exists.
