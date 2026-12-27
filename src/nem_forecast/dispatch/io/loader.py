"""Input loading behind an interface. Only this module knows the files are CSV."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import pandas as pd

from nem_forecast.dispatch.config import DispatchConfig
from nem_forecast.dispatch.prep.validate import InputError


class Loader(ABC):
    """Source of all model inputs. Implement this to change storage format."""

    @abstractmethod
    def load_unit_register(self) -> pd.DataFrame:
        """Unit register: DUID, REGION, MAXCAPACITY (max capacity), MLF (marginal loss factor),
        effective date."""

    @abstractmethod
    def load_bid_profiles(self) -> pd.DataFrame:
        """Time-invariant bid profile per DUID: REGION, PRICEBAND1-10 (prices), BANDAVAIL1-10
        (volumes in MW)."""

    @abstractmethod
    def load_demand(self) -> pd.DataFrame:
        """5-minute demand: columns interval_end (NEM time), region, mw.

        Unreadable dates here and in the register are returned blank, for the schemas to report.
        """

    @abstractmethod
    def input_files(self) -> dict[str, Path]:
        """Name -> path of every input file (hashed into run_meta.json)."""


class CsvLoader(Loader):
    """Loader reading the CSV files named in the config."""

    def __init__(self, cfg: DispatchConfig) -> None:
        self._cfg = cfg

    def load_unit_register(self) -> pd.DataFrame:
        df = pd.read_csv(self._cfg.unit_register)
        df = df.rename(columns={"TLF": "MLF"})  # AEMO's tables call the MLF a TLF
        if "DUDETAIL_EFFECTIVEDATE" in df.columns:  # if not, the schema reports it
            df["DUDETAIL_EFFECTIVEDATE"] = pd.to_datetime(
                df["DUDETAIL_EFFECTIVEDATE"], format="%Y/%m/%d", errors="coerce"
            )
        return df

    def load_bid_profiles(self) -> pd.DataFrame:
        return pd.read_csv(self._cfg.bid_profiles)

    def load_demand(self) -> pd.DataFrame:
        col = self._cfg.demand_column
        wanted = ["SETTLEMENTDATE", "REGIONID", col]
        present = pd.read_csv(self._cfg.demand, nrows=0).columns
        missing = [c for c in wanted if c not in present]
        if missing:
            raise InputError(f"demand: missing column(s) {missing} in {self._cfg.demand}")
        df = pd.read_csv(self._cfg.demand, usecols=wanted)
        out = pd.DataFrame(
            {
                "interval_end": pd.to_datetime(df["SETTLEMENTDATE"], errors="coerce"),
                "region": df["REGIONID"],
                "mw": df[col],
            }
        )
        return out[out["region"].isin(self._cfg.regions)].reset_index(drop=True)

    def input_files(self) -> dict[str, Path]:
        return {
            "bid_profiles": self._cfg.bid_profiles,
            "unit_register": self._cfg.unit_register,
            "demand": self._cfg.demand,
        }
