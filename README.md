# NEM Long-Term Forecasting

Two-phase long-term forecasting framework for the National Electricity Market (NEM).

1. **Expansion** – capacity expansion model (LP). Produces build/retire decisions and capacity prices (from duals).
2. **Dispatch** – chronological dispatch model (LP). Takes the expansion handoff and produces spot prices (from duals).

Both phases are built in [Pyomo](https://www.pyomo.org/) (`ConcreteModel`). The open-source
solver **HiGHS** (`highspy`, via Pyomo's `appsi_highs` interface) is the starting point. Gurobi may be
assessed later as an optional upgrade; switching is a config-only change (see below).

> Status: scaffolding only. No modelling logic, data or parameter values have been added yet.

## Requirements

- Python 3.13

## Install

Create and activate your own virtual environment, then:

```bash
pip install -e ".[dev]"
```

## Common commands

```bash
ruff check .
pytest
```

## Layout

| Path | Purpose |
|------|---------|
| `src/nem_forecast/shared/` | Data loading, economics, expansion→dispatch handoff |
| `src/nem_forecast/expansion/` | Phase 1 model: inputs, variables, constraints, model class, output parser |
| `src/nem_forecast/dispatch/` | Phase 2 model: same layout as expansion |
| `src/nem_forecast/pipeline.py` | Orchestrates the two phases |
| `config/base/` | Technologies, network and solver configuration |
| `config/scenarios/`, `config/sensitivities/` | Scenario and sensitivity overlays |
| `config/validation/tolerances.yaml` | Validation tolerances |
| `data/` | Raw and processed data (see `data/README.md`, `data/manifest.yaml`) |
| `tests/` | Toy, invariant, data, consistency and regression tests |
| `validation/` | Historical and ISP benchmark comparisons and reports |
| `docs/` | Build plans, architecture decision records, data sources |

## Design rules

- **Solver independence.** Formulation code (variables, constraints, objective) never imports or
  references a solver. Solver name and options live only in `config/base/solver.yaml`; each model
  class reads them when it creates the solver.
- **Duals.** Each model class declares `model.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)`.
  All dual extraction, sign-convention handling and rescaling (period weight, discount factor,
  half-hour factor) happens in the phase's output parser, never in the constraints.
- **LP only.** If a future feature needs a MIP, the model class fixes integers and re-solves as an
  LP to recover duals (documented TODO in `DispatchModel`).

See `docs/decisions/` for the reasoning behind these choices.
