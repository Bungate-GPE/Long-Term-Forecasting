"""Orchestration: read inputs, prepare band volumes and prices, build, solve, extract duals,
write outputs, check the solution.

Usage:  python -m nem_forecast.dispatch.run --config config.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nem_forecast.dispatch import checks, outputs, solve
from nem_forecast.dispatch.config import DispatchConfig, load_config
from nem_forecast.dispatch.io.loader import CsvLoader, Loader
from nem_forecast.dispatch.io.writer import CsvWriter, Writer
from nem_forecast.dispatch.model import DispatchModel
from nem_forecast.dispatch.prep.assemble import build_inputs
from nem_forecast.shared.data_loading import SolverConfig, load_solver_config

log = logging.getLogger("nem_forecast.dispatch")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_version() -> str | None:
    try:
        rev = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        return rev + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def _solver_config(cfg: DispatchConfig) -> SolverConfig:
    """Solver name/options from solver.yaml, with config.yaml `highs_options` merged over them."""
    base = load_solver_config(cfg.solver_config)
    return SolverConfig(name=base.name, options={**base.options, **cfg.highs_options})


def run(cfg: DispatchConfig, loader: Loader | None = None, writer: Writer | None = None) -> str:
    print("\n\nRUNNING\n\n")
    """Run one dispatch solve, write outputs and check the solution. Returns the run ID.

    Raises CheckError if the solution fails a check; the outputs are already written by then."""
    loader = loader or CsvLoader(cfg)
    stamp = datetime.now(UTC)
    run_id = cfg.run_id or f"{stamp:%Y%m%dT%H%M%S}_{cfg.config_hash()}"
    writer = writer or CsvWriter(cfg.results_dir, run_id)

    t0 = time.perf_counter()
    inputs = build_inputs(loader, cfg)
    prep_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    dm = DispatchModel(inputs, _solver_config(cfg))
    dm.build()
    build_s = time.perf_counter() - t0
    log.info("built model in %.1fs (%d band columns)", build_s, inputs.n_bands_cols)

    info = solve.solve_model(dm)
    log.info(
        "solved: %s objective=%.6g in %.1fs", info.termination, info.objective, info.solve_seconds
    )

    lam = solve.extract_balance_duals(dm)
    rho = outputs.prices_from_duals(lam, inputs)
    res = outputs.parse_outputs(dm.model, inputs, rho, with_band=True)  # checks need bands

    writer.write_region(res.region)
    writer.write_dispatch_unit(res.unit)
    if cfg.write_band_dispatch:
        writer.write_dispatch_band(res.band)
    meta: dict[str, Any] = {
        "run_id": run_id,
        "timestamp_utc": stamp.isoformat(),
        "config": cfg.to_jsonable(),
        "input_sha256": {k: _sha256(p) for k, p in loader.input_files().items()},
        "code_version": _git_version(),
        "solver": info.solver_name,
        "solver_version": info.solver_version,
        "termination": info.termination,
        "objective": info.objective,
        "problem_size": {"rows": info.rows, "columns": info.columns, "nonzeros": info.nonzeros},
        "n_units": len(inputs.duids),
        "n_intervals": inputs.n_intervals,
        "prep_seconds": prep_s,
        "build_seconds": build_s,
        "solve_seconds": info.solve_seconds,
    }
    writer.write_run_meta(meta)
    log.info("outputs written to %s", writer.location)

    report = checks.DispatchChecker(inputs, res).run()
    log.log(logging.WARNING if report.failed else logging.INFO, "%s", report.summary())
    report.raise_if_failed()
    return run_id


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="NEM dispatch engine, step 1 (coal-only LP)")
    parser.add_argument("--config", required=True, help="path to config.yaml")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(load_config(args.config))


if __name__ == "__main__":
    main()
