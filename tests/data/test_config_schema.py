"""config.yaml rules (Pydantic models in dispatch/config.py)."""

import copy

import pytest
import yaml

from nem_forecast.dispatch.config import load_config


@pytest.fixture
def raw(tmp_path):
    for name in ("bids.csv", "register.csv", "demand.csv", "solver.yaml"):
        (tmp_path / name).touch()
    return {
        "run": {"start": "2026-11-01 00:30", "end": "2026-11-01 01:00", "regions": ["NSW1"]},
        "paths": {
            "bid_profiles": str(tmp_path / "bids.csv"),
            "unit_register": str(tmp_path / "register.csv"),
            "demand": str(tmp_path / "demand.csv"),
            "solver_config": str(tmp_path / "solver.yaml"),
        },
        "parameters": {"V": 23200.0, "floor": -1000.0},
    }


@pytest.fixture
def load(tmp_path):
    def _load(raw):
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(raw), encoding="utf-8")
        return load_config(path)

    return _load


def test_valid_config_and_defaults(raw, load):
    before = copy.deepcopy(raw)
    cfg = load(raw)
    assert (cfg.V, cfg.floor, cfg.delta, cfg.use_mlf) == (23200.0, -1000.0, 0.5, True)
    assert (cfg.availability_mode, cfg.never_offered_rule) == ("full", "zero")
    assert cfg.demand_column == "COAL_MW"
    assert cfg.regions == ("NSW1",)
    assert cfg.highs_options == {}
    assert cfg.raw == before  # the config hash is taken from this


def test_quoted_false_is_false(raw, load):
    raw["parameters"]["use_mlf"] = "false"
    assert load(raw).use_mlf is False


@pytest.mark.parametrize(
    ("section", "key", "value", "message"),
    [
        ("parameters", "use_mfl", False, "parameters.use_mfl: Extra inputs"),
        ("parameters", "V", "abc", "parameters.V"),
        ("parameters", "V", 0, "parameters.V"),
        ("parameters", "V", float("inf"), "parameters.V"),
        ("parameters", "floor", 0, "parameters.floor"),
        ("parameters", "delta", 1.0, "parameters.delta"),
        ("run", "start", "2026-11-01 00:15", "run.start: .*half-hour"),
        ("run", "start", "2026-11-01 00:30+10:00", "run.start"),
        ("run", "end", "2026-10-31 00:00", "end is before start"),
        ("run", "regions", [], "run.regions"),
        ("run", "regions", ["NSW"], "run.regions.0"),
        ("run", "regions", ["NSW1", "NSW1"], "must not repeat"),
        ("paths", "demand", "no_such_file.csv", "paths.demand"),
        ("paths", "solver_config", "no_such_file.yaml", "paths.solver_config"),
        ("bands", "availability_mode", "half", "bands.availability_mode"),
        ("bands", "never_offered_rule", "ignore", "bands.never_offered_rule"),
    ],
)
def test_bad_value_is_named(raw, load, section, key, value, message):
    raw.setdefault(section, {})[key] = value
    with pytest.raises(ValueError, match=message):
        load(raw)


def test_unknown_section_rejected(raw, load):
    raw["paramters"] = {}
    with pytest.raises(ValueError, match="paramters"):
        load(raw)


def test_every_problem_reported_together(raw, load):
    del raw["paths"]["demand"]
    raw["parameters"]["V"] = -1
    with pytest.raises(ValueError) as exc:
        load(raw)
    assert "paths.demand: Field required" in str(exc.value)
    assert "parameters.V" in str(exc.value)
