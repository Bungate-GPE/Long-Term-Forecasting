"""Output writing behind an interface. Only this module knows the outputs are CSV/JSON files."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import pandas as pd


class Writer(ABC):
    """Sink for run outputs. Implement this to change storage format."""

    @abstractmethod
    def write_dispatch_unit(self, df: pd.DataFrame) -> None:
        """duid, region, interval_end, mw (summed over bands)."""

    @abstractmethod
    def write_dispatch_band(self, df: pd.DataFrame) -> None:
        """duid, region, interval_end, band, mw."""

    @abstractmethod
    def write_region(self, df: pd.DataFrame) -> None:
        """region, interval_end, price, unserved_mw, surplus_mw, net_demand_mw."""

    @abstractmethod
    def write_run_meta(self, meta: dict[str, Any]) -> None:
        """Run metadata (run ID, config, hashes, solver, sizes, timings)."""

    @property
    @abstractmethod
    def location(self) -> str:
        """Human-readable location of the outputs."""


class CsvWriter(Writer):
    """Writes into <results_dir>/<run_id>/."""

    def __init__(self, results_dir: Path, run_id: str) -> None:
        self._dir = Path(results_dir) / run_id
        self._dir.mkdir(parents=True, exist_ok=False)

    @property
    def location(self) -> str:
        return str(self._dir)

    def _csv(self, name: str, df: pd.DataFrame) -> None:
        df.to_csv(self._dir / name, index=False, date_format="%Y-%m-%d %H:%M:%S")

    def write_dispatch_unit(self, df: pd.DataFrame) -> None:
        self._csv("dispatch_unit.csv", df)

    def write_dispatch_band(self, df: pd.DataFrame) -> None:
        self._csv("dispatch_band.csv", df)

    def write_region(self, df: pd.DataFrame) -> None:
        self._csv("region.csv", df)

    def write_run_meta(self, meta: dict[str, Any]) -> None:
        with open(self._dir / "run_meta.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, default=str)
