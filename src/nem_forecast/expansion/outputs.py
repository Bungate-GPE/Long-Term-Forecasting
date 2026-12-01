"""Expansion output parser.

All dual extraction, sign-convention handling and rescaling (period weight, discount factor,
half-hour factor) happens here, never in the constraints.
"""

from __future__ import annotations

import pyomo.environ as pyo


def parse_outputs(model: pyo.ConcreteModel) -> object:
    """Turn a solved expansion model into results (build decisions, capacity prices).

    Reads duals from `model.dual`. TODO: implement.
    """
    raise NotImplementedError("Expansion output parsing not implemented yet.")
