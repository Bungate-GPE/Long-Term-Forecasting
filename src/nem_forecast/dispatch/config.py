"""Run configuration for the dispatch engine (loaded from config.yaml)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from nem_forecast.shared.data_loading import load_yaml

AVAILABILITY_MODES = ("full", "historical")
NEVER_OFFERED_RULES = ("zero", "error")


@dataclass(frozen=True)
class DispatchConfig:
    """All run settings (price cap, price floor, interval length, switches, paths)."""

    start: pd.Timestamp  # first interval end, NEM time
    end: pd.Timestamp  # last interval end (inclusive)
    regions: tuple[str, ...]
    run_id: str | None
    bid_profiles: Path
    unit_register: Path
    demand: Path
    solver_config: Path
    results_dir: Path
    demand_column: str
    V: float
    floor: float
    delta: float
    include_delta_in_objective: bool
    use_mlf: bool
    availability_mode: str
    never_offered_rule: str
    write_band_dispatch: bool
    highs_options: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, compare=False)

    def to_jsonable(self) -> dict[str, Any]:
        """The config as read from file (for run_meta.json)."""
        return json.loads(json.dumps(self.raw, default=str))

    def config_hash(self) -> str:
        """Short stable hash of the raw config, used in the default run ID."""
        blob = json.dumps(self.raw, sort_keys=True, default=str).encode()
        return hashlib.sha256(blob).hexdigest()[:8]


def load_config(path: str | Path) -> DispatchConfig:
    """Read and validate config.yaml. Raises ValueError with a clear message on bad values."""
    raw = load_yaml(path)
    try:
        run, paths, par = raw["run"], raw["paths"], raw["parameters"]
        bands = raw.get("bands", {})
        cfg = DispatchConfig(
            start=pd.Timestamp(run["start"]),
            end=pd.Timestamp(run["end"]),
            regions=tuple(run["regions"]),
            run_id=run.get("run_id"),
            bid_profiles=Path(paths["bid_profiles"]),
            unit_register=Path(paths["unit_register"]),
            demand=Path(paths["demand"]),
            solver_config=Path(paths.get("solver_config", "config/base/solver.yaml")),
            results_dir=Path(paths.get("results_dir", "results")),
            demand_column=raw.get("demand", {}).get("column", "COAL_MW"),
            V=float(par["V"]),
            floor=float(par["floor"]),
            delta=float(par.get("delta", 0.5)),
            include_delta_in_objective=bool(par.get("include_delta_in_objective", False)),
            use_mlf=bool(par.get("use_mlf", True)),
            availability_mode=str(bands.get("availability_mode", "full")),
            never_offered_rule=str(bands.get("never_offered_rule", "zero")),
            write_band_dispatch=bool(raw.get("outputs", {}).get("write_band_dispatch", False)),
            highs_options=dict(raw.get("highs_options") or {}),
            raw=raw,
        )
    except KeyError as exc:
        raise ValueError(f"config {path}: missing required key {exc}") from exc
    _check(cfg)
    return cfg


def _check(cfg: DispatchConfig) -> None:
    """Basic sanity checks on config values."""
    problems = []
    if cfg.end < cfg.start:
        problems.append("run.end is before run.start")
    for ts in (cfg.start, cfg.end):
        if ts.minute % 30 or ts.second:
            problems.append(f"{ts} is not on a half-hour boundary (intervals are labelled by end)")
    if cfg.availability_mode not in AVAILABILITY_MODES:
        problems.append(f"availability_mode must be one of {AVAILABILITY_MODES}")
    if cfg.never_offered_rule not in NEVER_OFFERED_RULES:
        problems.append(f"never_offered_rule must be one of {NEVER_OFFERED_RULES}")
    if cfg.floor >= 0 or cfg.V <= 0 or cfg.delta <= 0:
        problems.append("need floor < 0, V > 0, delta > 0")
    if not cfg.regions:
        problems.append("run.regions is empty")
    if problems:
        raise ValueError("invalid config: " + "; ".join(problems))


def as_dict(cfg: DispatchConfig) -> dict[str, Any]:
    """Flat dict view (debugging helper)."""
    return asdict(cfg)
