"""Background tt.db release check/download, mirroring ``db.ensure_db``.

The Streamlit app downloads ``tt.db`` inline with ``st.progress`` widgets.
The API exposes the same UX through a status object that the React client
polls while a release download runs.
"""

from __future__ import annotations

import gc
import os
import threading
import time
from typing import Any

import db

_state: dict[str, Any] = {
    "downloading": False,
    "progress": 0.0,
    "text": "",
    "error": None,
    "completed": False,
}
_lock = threading.Lock()


def status() -> dict[str, Any]:
    with _lock:
        return dict(_state)


def check_and_start() -> dict[str, Any]:
    """Return ``{"needs_update": bool}`` and kick off a download if needed."""
    if os.environ.get("PONG_MANAGED_DB") == "1":
        return {"needs_update": False, "status": status()}
    try:
        needs = db._db_needs_update()
    except Exception:
        needs = False
    if needs:
        start()
    return {"needs_update": needs, "status": status()}


def start() -> None:
    with _lock:
        if _state["downloading"]:
            return
        _state.update(
            downloading=True,
            progress=0.0,
            text="Connecting…",
            error=None,
            completed=False,
        )
    threading.Thread(target=_run, daemon=True).start()


def _run() -> None:
    """Stream tt.db from GitHub Releases, tracking progress in ``_state``."""
    import requests

    tmp_path = db.DB_PATH.with_name(f"{db.DB_PATH.name}.tmp")
    db.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if tmp_path.exists():
        tmp_path.unlink(missing_ok=True)

    try:
        with requests.get(db.DB_RELEASE_URL, stream=True, timeout=600) as response:
            response.raise_for_status()
            total = int(response.headers.get("content-length", 0))
            downloaded = 0
            with open(tmp_path, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    handle.write(chunk)
                    downloaded += len(chunk)
                    with _lock:
                        if total:
                            _state["progress"] = downloaded / total
                            _state["text"] = (
                                f"Downloading tt.db… {downloaded / 1e9:.2f} / {total / 1e9:.2f} GB"
                            )
                        else:
                            _state["text"] = f"Downloading tt.db… {downloaded / 1e9:.2f} GB"

        try:
            conn = db.get_conn()
            conn.close()
        except Exception:
            pass
        try:
            db.get_conn.clear()
        except Exception:
            pass

        for sidecar in (
            db.DB_PATH.parent / f"{db.DB_PATH.name}-wal",
            db.DB_PATH.parent / f"{db.DB_PATH.name}-shm",
        ):
            try:
                sidecar.unlink(missing_ok=True)
            except OSError:
                pass

        gc.collect()

        last_exc: Exception | None = None
        for attempt in range(8):
            try:
                os.replace(tmp_path, db.DB_PATH)
                last_exc = None
                break
            except PermissionError as exc:
                last_exc = exc
                if attempt == 7:
                    raise
                time.sleep(0.25 * (attempt + 1))
        if last_exc is not None:
            raise last_exc

        with _lock:
            _state["progress"] = 1.0
            _state["text"] = "Download complete!"
            _state["downloading"] = False
            _state["completed"] = True
    except Exception as exc:  # pragma: no cover - network failure path
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        with _lock:
            _state["downloading"] = False
            _state["error"] = f"Failed to download database: {exc}"
