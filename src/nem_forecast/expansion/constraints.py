"""Expansion model constraints and objective. Must not import or reference any solver.

No dual extraction, sign handling or rescaling here; that belongs in outputs.py.
"""

from __future__ import annotations

import pyomo.environ as pyo

from nem_forecast.expansion.inputs import ExpansionInputs


def add_constraints(model: pyo.ConcreteModel, inputs: ExpansionInputs) -> None:
    """Add constraints to `model`. TODO: implement."""
    raise NotImplementedError("Expansion constraints not implemented yet.")


def add_objective(model: pyo.ConcreteModel, inputs: ExpansionInputs) -> None:
    """Add the objective to `model`. TODO: implement."""
    raise NotImplementedError("Expansion objective not implemented yet.")
