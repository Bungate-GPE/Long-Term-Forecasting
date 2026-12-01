"""Orchestrates the two phases: expansion, handoff, dispatch."""

from __future__ import annotations


def run_pipeline() -> None:
    """Run expansion, hand its results to dispatch, then run dispatch.

    TODO: implement. Intended flow:
        1. Load config and data (shared.data_loading).
        2. Build, solve and parse the expansion model.
        3. Convert expansion outputs to dispatch inputs (shared.handoff).
        4. Build, solve and parse the dispatch model.
    """
    raise NotImplementedError("Pipeline not implemented yet.")
