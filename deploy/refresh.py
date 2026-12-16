"""Nightly data refresh for the API host (bare mode — no Streamlit UI).

Run by ``pong-refresh.timer`` (see ``deploy/README.md``):

1. ``git pull --ff-only`` — picks up the JSON artifacts committed nightly by
   GitHub Actions (predictions, rankings, backtest report, odds snapshots).
2. Downloads a newer ``tt.db`` release from GitHub Releases when one exists.

The API process needs no restart: JSON artifacts are read per request and the
downloader clears the cached SQLite connection after swapping the file.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

POLL_SECONDS = 15
MAX_MINUTES = 120


def main() -> int:
    print("== git pull ==")
    result = subprocess.run(["git", "pull", "--ff-only"], cwd=ROOT)
    if result.returncode != 0:
        print("git pull failed; continuing with the tt.db check", file=sys.stderr)

    import db
    from server import downloads

    try:
        needs = db._db_needs_update()
    except Exception as exc:
        print(f"release check failed: {exc}", file=sys.stderr)
        return 1

    if not needs:
        print("tt.db up to date")
        return 0

    print("new tt.db release published — downloading…")
    downloads.start()
    deadline = time.monotonic() + MAX_MINUTES * 60
    while time.monotonic() < deadline:
        state = downloads.status()
        if not state["downloading"]:
            break
        print(f"  {state['text']} ({state['progress']:.0%})", flush=True)
        time.sleep(POLL_SECONDS)
    else:
        print(f"download did not finish within {MAX_MINUTES} minutes", file=sys.stderr)
        return 1

    if state.get("error"):
        print(f"download failed: {state['error']}", file=sys.stderr)
        return 1

    print("tt.db updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
