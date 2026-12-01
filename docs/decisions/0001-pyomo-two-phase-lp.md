# 0001 – Pyomo and a two-phase LP structure

Status: Accepted

## Context
The project forecasts the NEM long term in two phases: capacity expansion, then dispatch.

## Decision
- Both phases are built as Pyomo `ConcreteModel`s so the solver can be swapped without touching
  formulation code.
- Both phases are LPs. Spot prices (dispatch) and capacity prices (expansion) are obtained from
  duals, exposed through `model.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)`.
- Formulation modules (`variables`, `constraints`, objective) never import or reference a solver.
- Dual extraction, sign-convention handling and rescaling (period weight, discount factor,
  half-hour factor) happen only in each phase's output parser, never in the constraints.
- The expansion result reaches dispatch through `shared/handoff.py`.

## Consequences
- Solver changes are config-only (see 0002).
- If a feature needs a MIP (e.g. true commitment), the model class fixes the integers and
  re-solves as an LP to recover duals. This is a TODO in `DispatchModel`, not implemented.
