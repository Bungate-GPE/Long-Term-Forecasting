"""Dispatch model constraints and objective. Must not import or reference any solver.

No dual extraction, sign handling or rescaling here; that belongs in solve.py / outputs.py.

Extension points (later steps add entries, they do not rewrite):
  * SupplyTerm  - contributes a linear expression per (region, interval) to the energy balance.
  * CostTerm    - contributes a linear expression to the objective (before the optional
    interval-length scaling).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np
import pyomo.environ as pyo

from nem_forecast.dispatch.inputs import DispatchInputs

# (region name, interval) -> linear expression of the MW supplied to that region and interval.
SupplyTerm = Callable[[pyo.ConcreteModel, DispatchInputs], Mapping[tuple[str, int], Any]]
# Linear expression of cost ($/h) added to the objective, before any interval-length scaling.
CostTerm = Callable[[pyo.ConcreteModel, DispatchInputs], Any]


def coal_supply(model: pyo.ConcreteModel, inputs: DispatchInputs) -> dict[tuple[str, int], Any]:
    """Total coal dispatch in each region and interval (all units, all bands)."""
    n_t = inputs.n_intervals
    keys = inputs.band_keys
    key = inputs.unit_region[inputs.band_g] * n_t + inputs.band_t
    order = np.argsort(key, kind="stable")
    edges = np.searchsorted(key[order], np.arange(inputs.n_regions * n_t + 1))
    out: dict[tuple[str, int], Any] = {}
    for flat in range(inputs.n_regions * n_t):
        cols = order[edges[flat] : edges[flat + 1]].tolist()
        r, t = divmod(flat, n_t)
        out[(inputs.regions[r], t)] = pyo.quicksum(model.p[keys[k]] for k in cols)
    return out


def add_energy_balance(
    model: pyo.ConcreteModel,
    inputs: DispatchInputs,
    supply_terms: Sequence[SupplyTerm],
) -> None:
    """Energy balance per region and interval: supply + unserved - surplus = net demand.

    The dual of each row is the spot price before any interval-length rescaling."""
    contributions = [term(model, inputs) for term in supply_terms]
    demand = {
        (r, t): float(inputs.demand[i, t])
        for i, r in enumerate(inputs.regions)
        for t in range(inputs.n_intervals)
    }

    def rule(m: pyo.ConcreteModel, r: str, t: int):
        supply = sum(c[(r, t)] for c in contributions)
        return supply + m.u[r, t] - m.s[r, t] == demand[(r, t)]

    model.balance = pyo.Constraint(model.R, model.T, rule=rule)


def coal_offer_cost(model: pyo.ConcreteModel, inputs: DispatchInputs) -> Any:
    """Offer cost: each band's dispatch times its offer price, over all units and intervals."""
    return pyo.quicksum(
        c * model.p[key] for key, c in zip(inputs.band_keys, inputs.band_c.tolist(), strict=True)
    )


def unserved_cost(model: pyo.ConcreteModel, inputs: DispatchInputs) -> Any:
    """Unserved-energy cost: the market price cap times unserved MW, over regions and intervals."""
    return inputs.V * pyo.quicksum(model.u.values())


def surplus_cost(model: pyo.ConcreteModel, inputs: DispatchInputs) -> Any:
    """Surplus cost: the negated price floor (+1000 $/MWh) times surplus MW. Makes the spot price
    equal the floor when surplus is the marginal item."""
    return -inputs.floor * pyo.quicksum(model.s.values())


SUPPLY_TERMS: tuple[SupplyTerm, ...] = (coal_supply,)
COST_TERMS: tuple[CostTerm, ...] = (coal_offer_cost, unserved_cost, surplus_cost)


def add_constraints(
    model: pyo.ConcreteModel,
    inputs: DispatchInputs,
    supply_terms: Sequence[SupplyTerm] = SUPPLY_TERMS,
) -> None:
    """Add the energy balance (band capacity is a variable bound, see variables.py)."""
    add_energy_balance(model, inputs, supply_terms)


def add_objective(
    model: pyo.ConcreteModel,
    inputs: DispatchInputs,
    cost_terms: Sequence[CostTerm] = COST_TERMS,
) -> None:
    """Minimise total cost: the sum of all cost terms, scaled by the interval length only if
    include_delta_in_objective is set."""
    z = sum(term(model, inputs) for term in cost_terms)
    print(z)
    xxxx
    if inputs.include_delta_in_objective:
        z = inputs.delta * z
    model.obj = pyo.Objective(expr=z, sense=pyo.minimize)
