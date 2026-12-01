"""Dispatch output parser.

All dual extraction, sign-convention handling and rescaling (period weight, discount factor,
half-hour factor) happens here, never in the constraints.
"""

from __future__ import annotations

import pyomo.environ as pyo


def parse_outputs(model: pyo.ConcreteModel) -> object:
    """Turn a solved dispatch model into results (dispatch, spot prices).

    Reads duals from `model.dual`. TODO: implement.
    """
    raise NotImplementedError("Dispatch output parsing not implemented yet.")
