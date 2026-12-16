"""FastAPI application: JSON API mirroring every Streamlit page, plus the
built React SPA (``web/dist``) when present.

Run from the repository root::

    python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

# Silence bare-mode streamlit cache warnings before the app modules import db.
for _logger_name in (
    "streamlit.runtime.caching.cache_data_api",
    "streamlit.runtime.scriptrunner_utils.script_run_context",
):
    logging.getLogger(_logger_name).setLevel(logging.ERROR)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import routes_analysis, routes_home, routes_players, routes_tools

ROOT = Path(__file__).parent.parent
DIST = ROOT / "web" / "dist"

app = FastAPI(title="Pong Odds API", version="1.0.0")

# Comma-separated list, e.g. CORS_ORIGINS="https://my-app.pages.dev,https://tt.example.com".
# Defaults to the local Vite dev server for same-machine development.
_cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()] or [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_home.router, prefix="/api")
app.include_router(routes_players.router, prefix="/api")
app.include_router(routes_analysis.router, prefix="/api")
app.include_router(routes_tools.router, prefix="/api")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


# ── Static React SPA (production build) ───────────────────────────────────────
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        candidate = DIST / full_path
        if full_path and candidate.is_file():
            # Hashed build assets are immutable; other static files revalidate.
            headers = (
                {"Cache-Control": "public, max-age=31536000, immutable"}
                if full_path.startswith("assets/")
                else {"Cache-Control": "no-cache"}
            )
            return FileResponse(candidate, headers=headers)
        # index.html must never be served from cache, or clients keep loading
        # stale hashed bundles after a rebuild.
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})