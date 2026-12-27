"""Pandera schemas for the dispatch input tables (one table at a time).

Rules that need more than one table live in prep/validate.py.
"""

from __future__ import annotations

import logging
import warnings

import numpy as np
import pandas as pd
import pandera.pandas as pa

log = logging.getLogger(__name__)

BANDS = tuple(range(1, 11))
PRICE_COLS = [f"PRICEBAND{b}" for b in BANDS]
AVAIL_COLS = [f"BANDAVAIL{b}" for b in BANDS]

PRICE_TOL = 1e-6  # $/MWh tolerance on the floor/cap limits
MLF_WARN_MIN = 0.5  # loss factors below this are a warning
MLF_MAX = 1.5  # loss factors above this (or <= 0) are an error
MAX_EXAMPLES = 5  # failing rows named per problem

# Pandera's own check names -> wording for the error message.
_CHECK_TEXT = {
    "not_nullable": "missing or unreadable value",
    "field_uniqueness": "duplicate value",
    "multiple_fields_uniqueness": "duplicate rows",
}


def _finite() -> pa.Check:
    return pa.Check(np.isfinite, error="value is not finite")


def bid_profile_schema(floor: float, cap: float) -> pa.DataFrameSchema:
    """One row per unit, prices within [floor, cap] and not decreasing across bands."""
    price = pa.Column(
        float,
        pa.Check.in_range(
            floor - PRICE_TOL, cap + PRICE_TOL, error=f"price outside [{floor:g}, {cap:g}]"
        ),
        coerce=True,
    )
    volume = pa.Column(
        float, [_finite(), pa.Check.ge(0, error="negative volume")], coerce=True
    )
    capacity = pa.Column(
        float, [_finite(), pa.Check.gt(0, error="capacity is not positive")], coerce=True
    )
    return pa.DataFrameSchema(
        {
            "DUID": pa.Column(str, unique=True),
            "REGION": pa.Column(str),
            "MAXCAPACITY": capacity,
            **{c: price for c in PRICE_COLS},
            **{c: volume for c in AVAIL_COLS},
        },
        checks=pa.Check(
            # A blank price is reported as missing, not as a decrease.
            lambda df: ~(df[PRICE_COLS].diff(axis=1) < 0).any(axis=1),
            error="prices decrease across bands",
        ),
    )


def unit_register_schema(use_mlf: bool) -> pa.DataFrameSchema:
    """One row per unit and effective date. Loss factors are checked only if they are used."""
    if use_mlf:
        mlf = pa.Column(
            float,
            [
                pa.Check.in_range(
                    0, MLF_MAX, include_min=False, error=f"loss factor outside (0, {MLF_MAX}]"
                ),
                pa.Check.ge(
                    MLF_WARN_MIN, error=f"loss factor below {MLF_WARN_MIN}", raise_warning=True
                ),
            ],
            coerce=True,
        )
    else:
        mlf = pa.Column(nullable=True)
    return pa.DataFrameSchema(
        {
            "DUID": pa.Column(str),
            "REGION": pa.Column(str),
            "MAXCAPACITY": pa.Column(
                float, [_finite(), pa.Check.gt(0, error="capacity is not positive")], coerce=True
            ),
            "MLF": mlf,
            "DUDETAIL_EFFECTIVEDATE": pa.Column(),  # parsed by the loader; bad dates are blank
        },
        unique=["DUID", "DUDETAIL_EFFECTIVEDATE"],
    )


def demand_schema() -> pa.DataFrameSchema:
    """5-minute demand as returned by the loader (interval_end, region, mw)."""
    return pa.DataFrameSchema(
        {
            "interval_end": pa.Column(  # parsed by the loader; bad timestamps are blank
                checks=pa.Check(
                    lambda s: s == s.dt.floor("5min"), error="timestamp not on a 5-minute mark"
                )
            ),
            "region": pa.Column(str),
            # Demand is coal generation for now, so it cannot be negative. Make this a warning
            # (raise_warning=True) once real net demand is used: that can go below zero.
            "mw": pa.Column(
                float, [_finite(), pa.Check.ge(0, error="negative demand")], coerce=True
            ),
        },
        unique=["region", "interval_end"],
    )


def validate_table(
    df: pd.DataFrame, schema: pa.DataFrameSchema, name: str, label_cols: list[str]
) -> tuple[pd.DataFrame, list[str]]:
    """Check `df` against `schema`. Returns (typed table, problems); warnings are logged.

    `label_cols` identify a row in messages (e.g. DUID). If there are problems the table is
    returned as it came in and must not be used.
    """
    problems: list[str] = []
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            df = schema.validate(df, lazy=True)
        except pa.errors.SchemaErrors as exc:
            problems = _describe(exc.failure_cases, df, name, label_cols)
    for w in caught:
        if issubclass(w.category, pa.errors.SchemaWarning):
            log.warning("%s: %s", name, w.message)
        else:
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno)
    return df, problems


def _describe(
    cases: pd.DataFrame, df: pd.DataFrame, name: str, label_cols: list[str]
) -> list[str]:
    """Turn Pandera's failure table into one readable line per failed rule."""
    # A missing or non-numeric column also makes later checks crash. Those crashes, and the
    # repeated dtype failure, only restate the real problem, so drop them if others remain.
    crash = cases["failure_case"].astype(str).str.match(r"(TypeError|KeyError|AttributeError)\(")
    noise = crash | cases["check"].astype(str).str.startswith("dtype(")
    if not noise.all():
        cases = cases[~noise]

    out = []
    for (check, column), grp in cases.groupby(["check", "column"], sort=False, dropna=False):
        check = str(check)
        if check == "column_in_dataframe":
            out += [f"{name}: missing column {c}" for c in grp["failure_case"]]
            continue
        table_rule = (grp["schema_context"] == "DataFrameSchema").all()
        if check.startswith("coerce_dtype"):
            text = "value is not a number"
        else:
            text = _CHECK_TEXT.get(check, check)
        where = "" if table_rule else f" {column}"
        rows = grp.drop_duplicates("index")
        examples = [
            _label(df, i, label_cols) + ("" if table_rule or pd.isna(v) else f" = {v}")
            for i, v in zip(rows["index"], rows["failure_case"], strict=True)
        ]
        more = f" and {len(examples) - MAX_EXAMPLES} more" if len(examples) > MAX_EXAMPLES else ""
        out.append(f"{name}{where}: {text} ({', '.join(examples[:MAX_EXAMPLES])}{more})")
    return list(dict.fromkeys(out))  # table rules repeat once per column


def _label(df: pd.DataFrame, index: object, label_cols: list[str]) -> str:
    """Name a row by its key columns, or by position if they are unavailable."""
    cols = [c for c in label_cols if c in df.columns]
    if index is None or index not in df.index or not cols or df.loc[index, cols].isna().any():
        return f"row {index}"
    return " ".join(str(v) for v in df.loc[index, cols])
