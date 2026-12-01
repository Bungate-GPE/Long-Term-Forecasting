"""Dispatch model sets and variables. Must not import or reference any solver.

Each step of the engine adds its own `add_*` function here and registers it in
`add_variables`; nothing existing needs rewriting.
"""

from __future__ import annotations

import pyomo.environ as pyo

from nem_forecast.dispatch.inputs import DispatchInputs


def add_sets(model: pyo.ConcreteModel, inputs: DispatchInputs) -> None:
    """Sets: regions, intervals (positions 0..T-1) and offered coal bands.

    The band set holds (unit, band 1-10, interval) only where the unit offers volume; bands
    with zero volume are left out.
    """
    model.R = pyo.Set(initialize=list(inputs.regions), ordered=True)
    model.T = pyo.RangeSet(0, inputs.n_intervals - 1)
    model.GBT = pyo.Set(dimen=3, initialize=inputs.band_keys, ordered=True)


def add_coal_variables(model: pyo.ConcreteModel, inputs: DispatchInputs) -> None:
    """Band dispatch (MW) per unit, band and interval, between 0 and the volume offered in that
    band. The limit is a variable bound, not a constraint row."""
    q = dict(zip(inputs.band_keys, inputs.band_q.tolist(), strict=True))
    model.p = pyo.Var(
        model.GBT, domain=pyo.NonNegativeReals, bounds=lambda m, g, b, t: (0.0, q[(g, b, t)])
    )


def add_slack_variables(model: pyo.ConcreteModel, inputs: DispatchInputs) -> None:
    """Unserved energy (MW) and surplus (MW) per region and interval; both >= 0, no upper bound."""
    model.u = pyo.Var(model.R, model.T, domain=pyo.NonNegativeReals)
    model.s = pyo.Var(model.R, model.T, domain=pyo.NonNegativeReals)


def add_variables(model: pyo.ConcreteModel, inputs: DispatchInputs) -> None:
    """Add all sets and variables. Later steps append their own add_* calls here."""
    add_sets(model, inputs)
    add_coal_variables(model, inputs)
    add_slack_variables(model, inputs)
