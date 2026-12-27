"""Input table rules (Pandera schemas), exercised through build_inputs on small CSV files."""

import logging
from pathlib import Path

import pandas as pd
import pytest

from nem_forecast.dispatch.config import DispatchConfig
from nem_forecast.dispatch.io.loader import CsvLoader
from nem_forecast.dispatch.prep.assemble import build_inputs
from nem_forecast.dispatch.prep.validate import InputError
from nem_forecast.dispatch.schemas import AVAIL_COLS, PRICE_COLS


class Case:
    """Two units, two half-hours. Tests edit the tables, then call build()."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.use_mlf = True
        self.bids = pd.DataFrame(
            {"DUID": ["A1", "B1"], "REGION": ["NSW1", "QLD1"], "MAXCAPACITY": [100.0, 200.0]}
        )
        for i, (p, q) in enumerate(zip(PRICE_COLS, AVAIL_COLS, strict=True)):
            self.bids[p] = -1000.0 + 100.0 * i
            self.bids[q] = [10.0, 20.0]
        self.register = pd.DataFrame(
            {
                "DUID": ["A1", "B1"],
                "REGION": ["NSW1", "QLD1"],
                "MAXCAPACITY": [100, 200],
                "MLF": [0.95, 1.0],
                "DUDETAIL_EFFECTIVEDATE": ["2025/01/01", "2025/01/01"],
            }
        )
        times = pd.date_range("2026-11-01 00:05", "2026-11-01 01:00", freq="5min")
        self.demand = pd.DataFrame(
            {
                "SETTLEMENTDATE": [str(t) for t in times] * 2,
                "REGIONID": ["NSW1"] * 12 + ["QLD1"] * 12,
                "COAL_MW": [50.0] * 12 + [80.0] * 12,
            }
        )

    def build(self):
        paths = {}
        for name in ("bids", "register", "demand"):
            paths[name] = self.folder / f"{name}.csv"
            getattr(self, name).to_csv(paths[name], index=False)
        cfg = DispatchConfig(
            start=pd.Timestamp("2026-11-01 00:30"),
            end=pd.Timestamp("2026-11-01 01:00"),
            regions=("QLD1", "NSW1"),
            run_id=None,
            bid_profiles=paths["bids"],
            unit_register=paths["register"],
            demand=paths["demand"],
            solver_config=self.folder / "solver.yaml",
            results_dir=self.folder,
            demand_column="COAL_MW",
            V=23200.0,
            floor=-1000.0,
            delta=0.5,
            include_delta_in_objective=False,
            use_mlf=self.use_mlf,
            availability_mode="full",
            never_offered_rule="zero",
            write_band_dispatch=False,
        )
        return build_inputs(CsvLoader(cfg), cfg)

    def errors(self) -> str:
        with pytest.raises(InputError) as exc:
            self.build()
        return str(exc.value)


@pytest.fixture
def case(tmp_path) -> Case:
    return Case(tmp_path)


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def test_valid_inputs_build_without_warnings(case, caplog):
    inputs = case.build()
    assert inputs.duids == ("B1", "A1")  # ordered by config region
    assert inputs.demand.tolist() == [[80.0, 80.0], [50.0, 50.0]]
    assert inputs.n_bands_cols == 2 * 10 * 2
    assert _warnings(caplog) == []


# --- bid profiles ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("PRICEBAND3", -950.0, "bid profiles: prices decrease across bands (A1)"),
        ("PRICEBAND10", 23201.0, "bid profiles PRICEBAND10: price outside"),
        ("PRICEBAND1", -1001.0, "bid profiles PRICEBAND1: price outside"),
        ("PRICEBAND4", None, "bid profiles PRICEBAND4: missing or unreadable value (A1)"),
        ("PRICEBAND4", "abc", "bid profiles PRICEBAND4: value is not a number (A1 = abc)"),
        ("BANDAVAIL2", -1.0, "bid profiles BANDAVAIL2: negative volume (A1 = -1.0)"),
        ("BANDAVAIL2", float("inf"), "bid profiles BANDAVAIL2: value is not finite"),
        ("MAXCAPACITY", 0.0, "bid profiles MAXCAPACITY: capacity is not positive"),
        ("DUID", None, "bid profiles DUID: missing"),
        ("DUID", "B1", "bid profiles DUID: duplicate value"),
        ("REGION", "NSW", "bid profiles: unknown regions ['NSW']"),
        ("REGION", "QLD1", "no coal units with bid profiles in region NSW1"),
    ],
)
def test_bad_bid_value(case, column, value, message):
    if isinstance(value, str):
        case.bids[column] = case.bids[column].astype(object)
    case.bids.loc[0, column] = value
    assert message in case.errors()


@pytest.mark.parametrize("column", ["DUID", "REGION", "MAXCAPACITY", "PRICEBAND7", "BANDAVAIL10"])
def test_missing_bid_column(case, column):
    case.bids = case.bids.drop(columns=column)
    assert f"bid profiles: missing column {column}" in case.errors()


def test_equal_prices_are_allowed(case):
    case.bids["PRICEBAND3"] = case.bids["PRICEBAND2"]
    case.build()


def test_eleventh_band_rejected(case):
    case.bids["PRICEBAND11"] = 500.0
    assert "bands must be 1-10 only" in case.errors()


def test_unit_outside_run_regions_does_not_block(case):
    extra = case.bids.iloc[[0]].assign(DUID="C1", REGION="VIC1", PRICEBAND1=-9999.0)
    case.bids = pd.concat([case.bids, extra], ignore_index=True)
    assert "C1" not in case.build().duids


# --- unit register --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("MAXCAPACITY", 0, "unit register MAXCAPACITY: capacity is not positive"),
        ("MLF", 0.0, "unit register MLF: loss factor outside (0, 1.5] (A1 = 0.0)"),
        ("MLF", 1.51, "unit register MLF: loss factor outside (0, 1.5]"),
        ("MLF", None, "unit register MLF: missing"),
        ("DUDETAIL_EFFECTIVEDATE", "not a date", "DUDETAIL_EFFECTIVEDATE: missing or unreadable"),
        ("REGION", "VIC1", "REGION differs between profile and register for ['A1']"),
        ("DUID", "ZZ", "no row for profiled DUIDs ['A1']"),
    ],
)
def test_bad_register_value(case, column, value, message):
    case.register.loc[0, column] = value
    assert message in case.errors()


@pytest.mark.parametrize(
    "column", ["DUID", "REGION", "MAXCAPACITY", "MLF", "DUDETAIL_EFFECTIVEDATE"]
)
def test_missing_register_column(case, column):
    case.register = case.register.drop(columns=column)
    assert f"unit register: missing column {column}" in case.errors()


def test_duplicate_register_entry(case):
    case.register = pd.concat([case.register, case.register.iloc[[0]]], ignore_index=True)
    assert "unit register: duplicate rows (A1, A1)" in case.errors()


@pytest.mark.parametrize("mlf", [0.5, 1.5])
def test_loss_factor_limits_are_inclusive(case, caplog, mlf):
    case.register.loc[0, "MLF"] = mlf
    case.build()
    assert _warnings(caplog) == []


def test_aemo_tlf_header_is_read_as_mlf(case):
    expected = case.build().band_c
    case.register = case.register.rename(columns={"MLF": "TLF"})
    assert case.build().band_c.tolist() == expected.tolist()


def test_low_loss_factor_warns_only(case, caplog):
    case.register.loc[0, "MLF"] = 0.49
    case.build()
    assert any("loss factor below 0.5" in m for m in _warnings(caplog))


def test_loss_factor_ignored_when_unused(case):
    case.use_mlf = False
    case.register["MLF"] = None
    case.build()


# --- demand ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("COAL_MW", -1.0, "demand mw: negative demand (NSW1 2026-11-01 00:05:00 = -1.0)"),
        ("COAL_MW", None, "demand mw: missing"),
        ("COAL_MW", "abc", "demand mw: value is not a number"),
        ("SETTLEMENTDATE", "not a date", "demand interval_end: missing or unreadable"),
        ("SETTLEMENTDATE", "2026-11-01 00:07:00", "timestamp not on a 5-minute mark"),
        ("SETTLEMENTDATE", "2026-11-01 00:10:00", "demand: duplicate rows"),
    ],
)
def test_bad_demand_value(case, column, value, message):
    case.demand[column] = case.demand[column].astype(object)
    case.demand.loc[0, column] = value
    assert message in case.errors()


@pytest.mark.parametrize("column", ["SETTLEMENTDATE", "REGIONID", "COAL_MW"])
def test_missing_demand_column(case, column):
    case.demand = case.demand.drop(columns=column)
    assert column in case.errors()


def test_incomplete_half_hour(case):
    case.demand = case.demand.drop(index=0)
    assert "without exactly six 5-min values" in case.errors()


def test_demand_outside_run_does_not_block(case):
    extra = pd.DataFrame(
        {"SETTLEMENTDATE": ["2026-12-01 00:05:00"], "REGIONID": ["NSW1"], "COAL_MW": [-5.0]}
    )
    case.demand = pd.concat([case.demand, extra], ignore_index=True)
    case.build()


# --- reporting ------------------------------------------------------------------------------


def test_problems_across_files_reported_together(case):
    case.bids.loc[0, "PRICEBAND3"] = -950.0
    case.register.loc[1, "MLF"] = 2.0
    case.demand.loc[0, "COAL_MW"] = -1.0
    msg = case.errors()
    assert "prices decrease" in msg
    assert "loss factor outside" in msg
    assert "negative demand" in msg


def test_conversion_failure_has_no_follow_on_noise(case):
    case.bids["PRICEBAND4"] = ["abc", "1"]
    msg = case.errors()
    assert msg.count("PRICEBAND4") == 1
    assert "TypeError" not in msg
