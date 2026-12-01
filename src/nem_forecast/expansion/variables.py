"""Expansion model variables. Must not import or reference any solver."""

from __future__ import annotations

import pyomo.environ as pyo

from nem_forecast.expansion.inputs import ExpansionInputs


def add_variables(model: pyo.ConcreteModel, inputs: ExpansionInputs) -> None:
    """Add decision variables to `model`. TODO: implement."""
    raise NotImplementedError("Expansion variables not implemented yet.")
