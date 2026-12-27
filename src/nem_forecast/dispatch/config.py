"""Run configuration for the dispatch engine (loaded from config.yaml).

The Pydantic models mirror the YAML sections and hold every rule. `load_config` checks the file
against them and returns the flat `DispatchConfig` the engine uses.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Self

import pandas as pd
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FilePath,
    NaiveDatetime,
    ValidationError,
    field_validator,
    model_validator,
)

from nem_forecast.shared.data_loading import load_yaml

Region = Literal["QLD1", "NSW1", "VIC1", "SA1", "TAS1"]


class _Section(BaseModel):
    """Base for all sections: unknown keys (usually typos) and inf/NaN are errors."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class RunSection(_Section):
    start: NaiveDatetime
    end: NaiveDatetime
    regions: list[Region] = Field(min_length=1)
    run_id: str | None = None

    @field_validator("start", "end")
    @classmethod
    def _on_half_hour(cls, v: NaiveDatetime) -> NaiveDatetime:
        if v.minute % 30 or v.second or v.microsecond:
            raise ValueError("must be on a half-hour boundary (intervals are labelled by end)")
        return v

    @field_validator("regions")
    @classmethod
    def _no_repeats(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("regions must not repeat")
        return v

    @model_validator(mode="after")
    def _end_not_before_start(self) -> Self:
        if self.end < self.start:
            raise ValueError("end is before start")
        return self


class PathsSection(_Section):
    bid_profiles: FilePath
    unit_register: FilePath
    demand: FilePath
    solver_config: FilePath = Field(Path("config/base/solver.yaml"), validate_default=True)
    results_dir: Path = Path("results")


class DemandSection(_Section):
    column: str = "COAL_MW"


class ParametersSection(_Section):
    V: float = Field(gt=0)
    floor: float = Field(lt=0)
    delta: float = 0.5
    include_delta_in_objective: bool = False
    use_mlf: bool = True

    @field_validator("delta")
    @classmethod
    def _half_hour(cls, v: float) -> float:
        if v != 0.5:
            raise ValueError("must be 0.5 (the engine only supports half-hour intervals)")
        return v


class BandsSection(_Section):
    availability_mode: Literal["full", "historical"] = "full"
    never_offered_rule: Literal["zero", "error"] = "zero"


class OutputsSection(_Section):
    write_band_dispatch: bool = False


class ConfigFile(_Section):
    """The whole of config.yaml."""

    run: RunSection
    paths: PathsSection
    parameters: ParametersSection
    demand: DemandSection = DemandSection()
    bands: BandsSection = BandsSection()
    outputs: OutputsSection = OutputsSection()
    highs_options: dict[str, Any] | None = None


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
    """Read and validate config.yaml. Raises ValueError listing every bad value."""
    raw = load_yaml(path)
    try:
        c = ConfigFile.model_validate(raw)
    except ValidationError as exc:
        problems = [
            f"{'.'.join(str(part) for part in e['loc']) or 'config'}: {e['msg']}"
            for e in exc.errors()
        ]
        raise ValueError(f"invalid config {path}:\n  - " + "\n  - ".join(problems)) from exc
    return DispatchConfig(
        start=pd.Timestamp(c.run.start),
        end=pd.Timestamp(c.run.end),
        regions=tuple(c.run.regions),
        run_id=c.run.run_id,
        **dict(c.paths),
        demand_column=c.demand.column,
        **dict(c.parameters),
        **dict(c.bands),
        **dict(c.outputs),
        highs_options=c.highs_options or {},
        raw=raw,
    )


def as_dict(cfg: DispatchConfig) -> dict[str, Any]:
    """Flat dict view (debugging helper)."""
    return asdict(cfg)
