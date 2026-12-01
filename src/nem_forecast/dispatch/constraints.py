"""Dispatch model constraints and objective. Must not import or reference any solver.

No dual extraction, sign handling or rescaling here; that belongs in outputs.py.
"""

from __future__ import annotations

import pyomo.environ as pyo

from nem_forecast.dispatch.inputs import DispatchInputs


def add_constraints(model: pyo.ConcreteModel, inputs: DispatchInputs) -> None:
    """Add constraints to `model`. TODO: implement."""
    raise NotImplementedError("Dispatch constraints not implemented yet.")


def add_objective(model: pyo.ConcreteModel, inputs: DispatchInputs) -> None:
    """Add the objective to `model`. TODO: implement."""
    raise NotImplementedError("Dispatch objective not implemented yet.")
