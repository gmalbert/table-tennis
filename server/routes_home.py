"""Home page, DB release management, and Upcoming Matches routes."""

from __future__ import annotations

import json
from datetime import date as _date
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
from fastapi import APIRouter

import db
from frontier_data import current_release_gates, feed_age_minutes, load_upcoming

from . import downloads
from .charts import fig_json
from .common import table

router = APIRouter()

ROOT = Path(__file__).parent.parent
ENRICHED_PATH = ROOT / "processed" / "upcoming_enriched.json"
FLASH_DIR = ROOT / "data" / "flashscore"
ET = ZoneInfo("America/New_York")

# Column defaults mirrored from pages/6_Upcoming_Matches.py (load_enriched).
_FIXTURE_DEFAULTS = {
    "Context": "Tier 4 · Domestic",
    "Tournament Tier": 4,
    "Reliability": "Low",
    "Interval": "—",
    "Abstain": True,
    "Best Set Score": "—",
    "Same-day Fatigue": "—",
    "Market Mode": "Paper-only",
    "AI Preview": "",
    "DraftKings Opening": "—",
    "DraftKings Odds": "—",
    "Market Implied %": "—",
    "Model Edge": "—",
    "Value Alert": "—",
}


def _json_safe(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        import math

        return None if math.isnan(value) or math.isinf(value) else value
    if hasattr(value, "item"):
        try:
            return _json_safe(value.item())
        except (ValueError, AttributeError):
            return str(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


@router.get("/health")
def health() -> dict:
    return {"db_ready": db.db_ready()}


@router.post("/db/check")
def db_check() -> dict:
    """Mirror ``db.ensure_db``: check the release and start a download if needed."""
    return downloads.check_and_start()


@router.get("/db/status")
def db_status() -> dict:
    return downloads.status()


@router.get("/home")
def home(min_confidence: str = "Low", min_coverage: str = "Low", min_sample_size: int = 0) -> dict:
    payload: dict = {"db_ready": db.db_ready()}
    if not payload["db_ready"]:
        return payload

    bets = db.top_upcoming_bets(
        n=15,
        min_confidence=min_confidence,
        min_coverage_tier=min_coverage,
        min_sample_size=min_sample_size,
    )
    if bets.empty:
        payload["bets"] = table(bets)
        payload["info"] = "No upcoming fixtures available. Run the nightly pre-compute script."
    else:
        _, generated_at = load_upcoming()
        age = feed_age_minutes(generated_at)
        payload["feed_caption"] = (
            f"Feed age: {age:.0f} minutes · live updates require a measured point-level feed"
            if age is not None
            else None
        )
        best = bets.iloc[0]
        payload["best"] = {
            "favorite": best["Favorite"],
            "win_pct": best["Win %"],
            "tournament": best["Tournament"],
            "why": best["Why"],
        }
        payload["bets"] = table(bets)

    audit, gates = current_release_gates()
    payload["release_caption"] = (
        f"Release gate: {gates['match_winner']['mode']} · "
        f"{audit['frozen_forecasts']:,}/1,000 frozen forecasts · "
        f"{audit['settled_bets']:,}/500 settled paper bets"
    )

    stats = db.summary_stats()
    payload["stats"] = {
        "matches": stats["matches"],
        "players": stats["players"],
        "tournaments": stats["tournaments"],
        "date_range": f"{stats['min_date'][:4]} – {stats['max_date'][:4]}",
    }

    df_year = db.matches_per_year()
    fig = px.bar(df_year, x="year", y="matches", labels={"year": "", "matches": "Matches"})
    fig.update_xaxes(dtick=1, tickformat="d")
    fig.update_layout(margin=dict(t=10, b=10), height=320)
    payload["matches_per_year_chart"] = fig_json(fig)

    df_t = db.top_tournaments(15)
    fig2 = px.bar(
        df_t.sort_values("matches"),
        x="matches",
        y="tournament_name",
        orientation="h",
        labels={"matches": "Matches", "tournament_name": ""},
    )
    fig2.update_yaxes(automargin=True)
    fig2.update_layout(margin=dict(t=10, b=10, l=10), height=400)
    payload["top_tournaments_chart"] = fig_json(fig2)
    return payload


def _load_enriched() -> tuple[list[dict], str]:
    """Port of ``load_enriched`` in pages/6_Upcoming_Matches.py."""
    if not ENRICHED_PATH.exists():
        return [], ""
    try:
        data = json.loads(ENRICHED_PATH.read_text(encoding="utf-8"))
    except Exception:
        return [], ""
    fixtures = data.get("fixtures", [])
    generated_at = data.get("generated_at", "")
    if not fixtures:
        return [], generated_at

    df = pd.DataFrame(fixtures)
    for column, default in _FIXTURE_DEFAULTS.items():
        if column not in df.columns:
            df[column] = default

    now_et = datetime.now(ET)

    def to_et(row) -> tuple[str, str]:
        raw_time = row.get("Time", "")
        raw_date = row.get("_date", "")
        if not raw_time or not raw_date:
            return raw_date, raw_time
        try:
            dt_utc = datetime.strptime(f"{raw_date} {raw_time}", "%Y-%m-%d %H:%M").replace(
                tzinfo=timezone.utc
            )
            dt_et = dt_utc.astimezone(ET)
            return dt_et.strftime("%Y-%m-%d"), dt_et.strftime("%H:%M")
        except Exception:
            return raw_date, raw_time

    et_cols = df.apply(to_et, axis=1, result_type="expand")
    df["_date"] = et_cols[0]
    df["Time"] = et_cols[1]

    def _is_future(row) -> bool:
        raw_date = row.get("_date", "")
        raw_time = row.get("Time", "")
        if not raw_date or not raw_time:
            return True
        try:
            dt_et = datetime(
                *map(int, raw_date.split("-")),
                *map(int, raw_time.split(":")),
                tzinfo=ET,
            )
            return dt_et > now_et
        except Exception:
            return True

    df = df[df.apply(_is_future, axis=1)]
    return [{k: _json_safe(v) for k, v in row.items()} for row in df.to_dict("records")], generated_at


@router.get("/upcoming")
def upcoming() -> dict:
    fixtures, generated_at = _load_enriched()
    if not fixtures:
        today = _date.today()
        end = today + timedelta(days=3)
        return {
            "empty": True,
            "generated_at": generated_at,
            "warning": (
                "No upcoming fixtures found. Run the nightly pre-compute script to populate this page:\n\n"
                "```\n"
                f"python scripts/tt_scraper.py sofa --start {today} --end {end} --no-stats\n"
                "python scripts/tt_precompute.py\n"
                "```"
            ),
        }
    return {
        "empty": False,
        "generated_at": generated_at,
        "fixtures": fixtures,
    }


@router.get("/upcoming/ticker")
def upcoming_ticker() -> dict:
    """Port of the 60s live-score-ticker fragment on the Upcoming page."""
    live_path = FLASH_DIR / _date.today().isoformat() / "matches.json"
    if not live_path.exists():
        return {
            "kind": "no_file",
            "caption": "Live ticker: no major-event feed file for today · forecast probabilities remain pre-match only",
        }
    try:
        live = json.loads(live_path.read_text(encoding="utf-8")).get("matches", [])
    except Exception:
        return {"kind": "invalid", "caption": "Live ticker: today's feed is quarantined because it is not valid JSON"}
    majors = [
        m
        for m in live
        if any(k in str(m.get("tournament", "")).casefold() for k in ("grand smash", "world tour", "champions"))
    ]
    if not majors:
        return {
            "kind": "no_majors",
            "caption": "Live ticker: no Grand Smash, World Tour, or Champions matches in today's feed",
        }
    rows = [
        {
            "Event": m.get("tournament", ""),
            "Match": f"{m.get('home_player', '')} vs {m.get('away_player', '')}",
            "Score": f"{m.get('score_home', '—')}–{m.get('score_away', '—')}",
            "Feed": "Flashscore · 60s refresh",
        }
        for m in majors
    ]
    return {"kind": "ok", "table": table(pd.DataFrame(rows))}