"""Config and data loading helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


def load_yaml(path: str | Path) -> dict[str, Any]:
    """Read a YAML file and return its contents as a dict (empty dict if the file is empty)."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@dataclass(frozen=True)
class SolverConfig:
    """Solver settings, as read from config/base/solver.yaml."""

    name: str
    options: dict[str, Any] = field(default_factory=dict)


def load_solver_config(path: str | Path = "config/base/solver.yaml") -> SolverConfig:
    """Load solver name and options. This is the only source of solver settings."""
    raw = load_yaml(path)["solver"]
    return SolverConfig(name=raw["name"], options=raw.get("options") or {})


def load_data() -> None:
    """TODO: load raw/processed data described in data/manifest.yaml."""
    raise NotImplementedError("Data loading not implemented yet.")
