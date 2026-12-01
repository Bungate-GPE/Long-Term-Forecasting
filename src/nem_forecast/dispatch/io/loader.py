"""Input loading behind an interface. Only this module knows the files are CSV."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import pandas as pd

from nem_forecast.dispatch.config import DispatchConfig


class Loader(ABC):
    """Source of all model inputs. Implement this to change storage format."""

    @abstractmethod
    def load_unit_register(self) -> pd.DataFrame:
        """Unit register: DUID, REGION, MAXCAPACITY (max capacity), TLF (loss factor), effective
        date."""

    @abstractmethod
    def load_bid_profiles(self) -> pd.DataFrame:
        """Time-invariant bid profile per DUID: REGION, PRICEBAND1-10 (prices), BANDAVAIL1-10
        (volumes in MW)."""

    @abstractmethod
    def load_demand(self) -> pd.DataFrame:
        """5-minute demand: columns interval_end (NEM time), region, mw."""

    @abstractmethod
    def input_files(self) -> dict[str, Path]:
        """Name -> path of every input file (hashed into run_meta.json)."""


class CsvLoader(Loader):
    """Loader reading the CSV files named in the config."""

    def __init__(self, cfg: DispatchConfig) -> None:
        self._cfg = cfg

    def load_unit_register(self) -> pd.DataFrame:
        df = pd.read_csv(self._cfg.unit_register)
        df["DUDETAIL_EFFECTIVEDATE"] = pd.to_datetime(
            df["DUDETAIL_EFFECTIVEDATE"], format="%Y/%m/%d"
        )
        return df

    def load_bid_profiles(self) -> pd.DataFrame:
        return pd.read_csv(self._cfg.bid_profiles)

    def load_demand(self) -> pd.DataFrame:
        col = self._cfg.demand_column
        df = pd.read_csv(self._cfg.demand, usecols=["SETTLEMENTDATE", "REGIONID", col])
        out = pd.DataFrame(
            {
                "interval_end": pd.to_datetime(df["SETTLEMENTDATE"]),
                "region": df["REGIONID"],
                "mw": df[col].astype(float),
            }
        )
        return out[out["region"].isin(self._cfg.regions)].reset_index(drop=True)

    def input_files(self) -> dict[str, Path]:
        return {
            "bid_profiles": self._cfg.bid_profiles,
            "unit_register": self._cfg.unit_register,
            "demand": self._cfg.demand,
        }
