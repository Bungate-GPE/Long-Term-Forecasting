"""Dispatch model variables. Must not import or reference any solver."""

from __future__ import annotations

import pyomo.environ as pyo

from nem_forecast.dispatch.inputs import DispatchInputs


def add_variables(model: pyo.ConcreteModel, inputs: DispatchInputs) -> None:
    """Add decision variables to `model`. TODO: implement."""
    raise NotImplementedError("Dispatch variables not implemented yet.")
