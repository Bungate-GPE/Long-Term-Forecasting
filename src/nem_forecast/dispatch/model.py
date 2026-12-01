"""Dispatch model class."""

from __future__ import annotations

from collections.abc import Sequence

import pyomo.environ as pyo

from nem_forecast.dispatch import constraints, variables
from nem_forecast.dispatch.inputs import DispatchInputs
from nem_forecast.shared.data_loading import SolverConfig


class DispatchModel:
    """Builds and solves the dispatch LP.

    The solver is created from `solver_config` (config/base/solver.yaml, with HiGHS options from
    config.yaml merged by the caller) and nowhere else.

    TODO: if a feature needs a MIP (e.g. true commitment), fix the integer variables and
    re-solve as an LP to recover duals (spot prices come from duals). Not implemented;
    no solver-specific code paths beyond the factory call in `_create_solver`.
    """

    def __init__(self, inputs: DispatchInputs, solver_config: SolverConfig) -> None:
        self.inputs = inputs
        self.solver_config = solver_config
        self.model = pyo.ConcreteModel()
        # Duals are read from here by solve.py (spot prices come from duals).
        self.model.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)

    def build(
        self,
        supply_terms: Sequence[constraints.SupplyTerm] = constraints.SUPPLY_TERMS,
        cost_terms: Sequence[constraints.CostTerm] = constraints.COST_TERMS,
    ) -> None:
        """Assemble variables, constraints and objective."""
        variables.add_variables(self.model, self.inputs)
        constraints.add_constraints(self.model, self.inputs, supply_terms)
        constraints.add_objective(self.model, self.inputs, cost_terms)

    def _create_solver(self):
        """The only solver-specific call in this class: the solver factory."""
        solver = pyo.SolverFactory(self.solver_config.name)
        for key, value in self.solver_config.options.items():
            solver.options[key] = value
        return solver

    def solve(self):
        """Solve the model and return the Pyomo results object."""
        return self._create_solver().solve(self.model)
