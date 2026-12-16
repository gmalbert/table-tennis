"""Precompute the leakage-safe backtest report consumed by the app.

The Backtesting page only *reads* ``processed/backtest_report.json``; the
resource-intensive event-time replay runs here — nightly via GitHub Actions
(``.github/workflows/backtest.yml``) or manually::

    python -X utf8 scripts/tt_backtest.py [--window 180]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

# Silence bare-mode streamlit cache warnings before db imports.
for _name in (
    "streamlit.runtime.caching.cache_data_api",
    "streamlit.runtime.scriptrunner_utils.script_run_context",
):
    logging.getLogger(_name).setLevel(logging.ERROR)

import db

OUT_PATH = ROOT / "processed" / "backtest_report.json"

SUMMARY_KEYS = (
    "matches",
    "accuracy",
    "brier",
    "log_loss",
    "coverage",
    "ece",
    "method",
    "evaluation_start",
    "quarantined_rows_excluded",
)


def _jsonable(value):
    """Convert numpy scalars (and anything else exotic) to plain JSON types."""
    if hasattr(value, "item"):  # numpy scalar
        return value.item()
    return str(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Precompute the backtest report JSON.")
    parser.add_argument("--window", type=int, default=180, help="Backtest window in days (30-720).")
    args = parser.parse_args()
    window = max(30, min(720, args.window))

    if not db.db_ready():
        raise SystemExit("Database not built yet. Run: python scripts/tt_build_db.py")

    print(f"Running event-time replay over the last {window} days...", flush=True)
    by_bucket, summary = db.backtest_prediction_report(window_days=window)
    if by_bucket.empty:
        raise SystemExit("No ended matches available for the selected window.")

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "window_days": window,
        "summary": {key: summary.get(key, 0) for key in SUMMARY_KEYS},
        # to_json round-trip normalizes numpy dtypes to plain Python types.
        "buckets": json.loads(by_bucket.to_json(orient="records")),
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2, default=_jsonable), encoding="utf-8")

    s = payload["summary"]
    print(
        f"Backtest report written to {OUT_PATH.name}: {s['matches']:,} matches, "
        f"accuracy {float(s['accuracy']) * 100:.1f}%, brier {float(s['brier']):.4f} "
        f"(window {payload['window_days']}d, generated {payload['generated_at']})"
    )


if __name__ == "__main__":
    main()