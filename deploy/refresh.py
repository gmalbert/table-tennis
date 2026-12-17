"""Nightly data refresh for the API host (bare mode — no Streamlit UI).

Run by ``pong-refresh.timer`` (see ``deploy/README.md``):

1. ``git pull --ff-only`` — picks up the JSON artifacts committed nightly by
   GitHub Actions (predictions, rankings, backtest report, odds snapshots).
2. Downloads a newer ``tt.db`` release from GitHub Releases when one exists.

systemd restarts the API after a successful refresh to reopen its SQLite
connection and load any code changes pulled from Git.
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
    subprocess.run(["git", "pull", "--ff-only"], cwd=ROOT, check=True)

    import db
    from server import downloads

    version = db._fetch_release_version()
    if version is None:
        print("could not determine the published tt.db version", file=sys.stderr)
        return 1

    version_file = db.DB_PATH.with_suffix(".db.version")
    if db.DB_PATH.is_file() and version_file.is_file() and version_file.read_text().strip() == version:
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

    if not state["completed"]:
        print("download did not complete", file=sys.stderr)
        return 1

    version_file.write_text(version + "\n")
    print("tt.db updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
