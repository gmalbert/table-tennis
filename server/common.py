"""Shared helpers for API routes: DataFrame → JSON-serializable tables."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd


def _cell(value: Any) -> Any:
    """Convert a single DataFrame cell to a JSON-safe primitive."""
    if value is None:
        return None
    # numpy scalars
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            value = str(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, (int, str, bool)):
        return value
    if isinstance(value, (pd.Timestamp,)):
        if pd.isna(value):
            return None
        if value.hour == 0 and value.minute == 0 and value.second == 0:
            return value.strftime("%Y-%m-%d")
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if value is pd.NaT:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def table(df: pd.DataFrame | None) -> dict[str, list[Any]]:
    """Render a DataFrame the way ``st.dataframe`` shows it (header row + rows)."""
    if df is None:
        return {"columns": [], "rows": []}
    columns = [str(col) for col in df.columns]
    rows = [[_cell(value) for value in record] for record in df.itertuples(index=False, name=None)]
    return {"columns": columns, "rows": rows}


def records(rows: list[dict[str, Any]]) -> dict[str, list[Any]]:
    """Render a list of dicts with stable column order (union of keys)."""
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    return {"columns": columns, "rows": [[_cell(row.get(col)) for col in columns] for row in rows]}