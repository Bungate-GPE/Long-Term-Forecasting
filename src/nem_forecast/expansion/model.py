"""Expansion model class."""

from __future__ import annotations

import pyomo.environ as pyo

from nem_forecast.expansion import constraints, variables
from nem_forecast.expansion.inputs import ExpansionInputs
from nem_forecast.shared.data_loading import SolverConfig


class ExpansionModel:
    """Builds and solves the expansion LP.

    The solver is created from `solver_config` (config/base/solver.yaml) and nowhere else.
    """

    def __init__(self, inputs: ExpansionInputs, solver_config: SolverConfig) -> None:
        self.inputs = inputs
        self.solver_config = solver_config
        self.model = pyo.ConcreteModel()
        # Duals are read from here by outputs.py (capacity prices come from duals).
        self.model.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)

    def build(self) -> None:
        """Assemble variables, constraints and objective."""
        variables.add_variables(self.model, self.inputs)
        constraints.add_constraints(self.model, self.inputs)
        constraints.add_objective(self.model, self.inputs)

    def _create_solver(self):
        """The only solver-specific call in this class: the solver factory."""
        solver = pyo.SolverFactory(self.solver_config.name)
        # TODO: confirm how options are applied for the chosen interface (see ADR 0002).
        for key, value in self.solver_config.options.items():
            solver.options[key] = value
        return solver

    def solve(self):
        """Solve the model and return the Pyomo results object."""
        return self._create_solver().solve(self.model)
