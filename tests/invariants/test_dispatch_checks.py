"""Solution checks: a correct solve passes, and each check catches the fault it is there for."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from nem_forecast.dispatch import checks, outputs, run, solve
from nem_forecast.dispatch.inputs import DispatchInputs
from nem_forecast.dispatch.model import DispatchModel
from nem_forecast.shared.data_loading import SolverConfig

# (unit, band) -> (offered MW, offer price). Units A1, A2 are in region A; B1 is in region B.
OFFERS = {
    ("A1", 1): (100.0, 20.0),
    ("A1", 2): (100.0, 50.0),
    ("A2", 1): (100.0, 30.0),
    ("A2", 2): (100.0, 80.0),
    ("B1", 1): (100.0, 10.0),
    ("B1", 2): (100.0, 40.0),
}
UNITS = ("A1", "A2", "B1")
SOLVER = SolverConfig(name="appsi_highs")


def make_inputs(demand, offers=OFFERS) -> DispatchInputs:
    demand = np.asarray(demand, dtype=float)
    n_t = demand.shape[1]
    cols = [(UNITS.index(u), b - 1, t, *v) for (u, b), v in offers.items() for t in range(n_t)]
    g, b, t, q, c = (np.array(x) for x in zip(*cols, strict=True))
    return DispatchInputs(
        regions=("A", "B"),
        intervals=pd.date_range("2026-11-01 00:30", periods=n_t, freq="30min"),
        duids=UNITS,
        unit_region=np.array([0, 0, 1]),
        demand=demand,
        band_g=g, band_b=b, band_t=t, band_q=q, band_c=c,
        V=1000.0, floor=-1000.0, delta=0.5, include_delta_in_objective=False,
    )


def solve_case(inputs: DispatchInputs) -> outputs.DispatchResults:
    dm = DispatchModel(inputs, SOLVER)
    dm.build()
    solve.solve_model(dm)
    rho = outputs.prices_from_duals(solve.extract_balance_duals(dm), inputs)
    return outputs.parse_outputs(dm.model, inputs, rho, with_band=True)


def failed(inputs, res) -> set[str]:
    return {r.name for r in checks.DispatchChecker(inputs, res).run().failed}


@pytest.fixture
def case():
    """Region A: 230 MW then 150 MW, so A1 band 2 then A2 band 1 is marginal. Region B: 50, 150."""
    inputs = make_inputs([[230.0, 150.0], [50.0, 150.0]])
    return inputs, solve_case(inputs)


def set_mw(res, duid, band, mw, t=0) -> None:
    df = res.band
    row = df.index[(df["duid"] == duid) & (df["band"] == band)][t]
    df.loc[row, "mw"] = mw


def set_region(res, region, col, value, t=0) -> None:
    df = res.region
    df.loc[df.index[df["region"] == region][t], col] = value


def test_correct_solution_passes(case) -> None:
    inputs, res = case
    assert res.region["price"].tolist() == pytest.approx([50.0, 30.0, 10.0, 40.0])
    report = checks.DispatchChecker(inputs, res).run()
    assert report.failed == []
    assert all(r.n_tested > 0 for r in report.results)
    assert report.headline() == "solution checks: 9 run, 9 passed, 0 failed"
    report.raise_if_failed()


@pytest.mark.parametrize(
    "demand",
    [
        [[200.0, 400.0], [100.0, 200.0]],  # exactly on band edges
        [[0.0, 500.0], [0.0, 300.0]],  # nothing used; more than all offers (unserved)
        [[-10.0, 100.0], [-10.0, 100.0]],  # negative net demand (surplus)
    ],
)
def test_edge_case_solutions_pass(demand) -> None:
    inputs = make_inputs(demand)
    assert failed(inputs, solve_case(inputs)) == set()


# Corruptions of region A, interval 0. Correct values: A1 = 100, 30; A2 = 100, 0; price 50.


def test_missing_value(case) -> None:
    inputs, res = case
    set_region(res, "A", "price", np.nan)
    assert "values_finite" in failed(inputs, res)


def test_missing_dispatch(case) -> None:
    inputs, res = case
    set_mw(res, "A1", 1, np.nan)
    assert {"values_finite", "energy_balance", "band_limits"} <= failed(inputs, res)


def test_energy_balance(case) -> None:
    inputs, res = case
    set_mw(res, "A1", 2, 31.0)
    assert failed(inputs, res) == {"energy_balance"}


@pytest.mark.parametrize(("band1", "band2"), [(130.0, 0.0), (135.0, -5.0)])
def test_band_limits(case, band1, band2) -> None:
    inputs, res = case
    set_mw(res, "A1", 1, band1)
    set_mw(res, "A1", 2, band2)
    assert "band_limits" in failed(inputs, res)


@pytest.mark.parametrize("col", ["unserved_mw", "surplus_mw"])
def test_slack_non_negative(case, col) -> None:
    inputs, res = case
    set_region(res, "A", col, -5.0)
    assert "slack_non_negative" in failed(inputs, res)


def test_band_order(case) -> None:
    inputs, res = case
    set_mw(res, "A1", 1, 60.0)
    set_mw(res, "A1", 2, 70.0)
    report = checks.DispatchChecker(inputs, res).run()
    result = next(r for r in report.results if r.name == "band_order")
    assert result.failures == [
        "A1 band 2, 2026-11-01 00:30: 70.000 MW used at $50.00 while A1 band 1 had "
        "40.000 MW spare at $20.00"
    ]


def test_merit_order_across_units_only(case) -> None:
    """Each unit fills its own bands in order, but A1 band 2 runs ahead of cheaper A2 band 1."""
    inputs, res = case
    set_mw(res, "A1", 2, 60.0)
    set_mw(res, "A2", 1, 70.0)
    bad = failed(inputs, res)
    assert "merit_order" in bad
    assert "band_order" not in bad


@pytest.mark.parametrize(
    ("price", "expected"),
    [
        (50.5, {"price_part_used_band"}),
        (25.0, {"price_part_used_band", "price_full_band"}),  # below A2 band 1 (30, full)
        (90.0, {"price_part_used_band", "price_unused_band"}),  # above A2 band 2 (80, unused)
    ],
)
def test_price_checks(case, price, expected) -> None:
    inputs, res = case
    set_region(res, "A", "price", price)
    assert failed(inputs, res) == expected


def test_equal_priced_bands_fill_in_any_order() -> None:
    offers = {**OFFERS, ("A1", 2): (100.0, 20.0)}
    inputs = make_inputs([[50.0], [50.0]], offers)
    res = solve_case(inputs)
    for band1, band2 in ((50.0, 0.0), (0.0, 50.0), (25.0, 25.0)):
        set_mw(res, "A1", 1, band1)
        set_mw(res, "A1", 2, band2)
        assert failed(inputs, res) == set()


def test_custom_check_and_severity(case) -> None:
    inputs, res = case

    def always_fails(d: checks.CheckData) -> checks.Outcome:
        return checks.Outcome(30, [f"problem {i}" for i in range(checks.MAX_LISTED + 5)])

    def report(severity):
        extra = checks.Check("custom", always_fails, severity)
        return checks.DispatchChecker(inputs, res, (*checks.CHECKS, extra)).run()

    warn = report(checks.WARNING)
    warn.raise_if_failed()
    text = warn.summary()
    assert "10 run, 9 passed, 1 failed" in text
    assert text.count("problem ") == checks.MAX_LISTED
    assert "... and 5 more" in text
    assert len(warn.failed[0].failures) == checks.MAX_LISTED + 5

    with pytest.raises(checks.CheckError, match="custom"):
        report(checks.ERROR).raise_if_failed()


def test_unknown_severity_rejected() -> None:
    with pytest.raises(ValueError, match="severity"):
        checks.Check("x", checks.band_order, "eror")


def test_band_results_required(case) -> None:
    inputs, res = case
    res.band = None
    with pytest.raises(ValueError, match="band results"):
        checks.DispatchChecker(inputs, res)


class RecordingWriter:
    """Stands in for CsvWriter; records which tables were written."""

    location = "memory"

    def __init__(self) -> None:
        self.written: list[str] = []

    def __getattr__(self, name):
        if name.startswith("write_"):
            return lambda _: self.written.append(name)
        raise AttributeError(name)


@pytest.mark.parametrize("write_band", [False, True])
def test_run_writes_outputs_before_raising(case, monkeypatch, write_band) -> None:
    inputs, _ = case
    good_prices = outputs.prices_from_duals
    monkeypatch.setattr(run, "build_inputs", lambda loader, cfg: inputs)
    monkeypatch.setattr(run, "_solver_config", lambda cfg: SOLVER)
    cfg = SimpleNamespace(run_id="test", write_band_dispatch=write_band, to_jsonable=dict)
    loader = SimpleNamespace(input_files=dict)
    expected = {"write_region", "write_dispatch_unit", "write_run_meta"}
    if write_band:
        expected.add("write_dispatch_band")

    writer = RecordingWriter()
    assert run.run(cfg, loader, writer) == "test"
    assert set(writer.written) == expected

    monkeypatch.setattr(outputs, "prices_from_duals", lambda lam, inp: good_prices(lam, inp) + 1)
    writer = RecordingWriter()
    with pytest.raises(checks.CheckError):
        run.run(cfg, loader, writer)
    assert set(writer.written) == expected
