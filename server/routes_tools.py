"""Betting Tools, Model Lab, and Data Quality routes."""

from __future__ import annotations

import math
import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import plotly.express as px
from fastapi import APIRouter
from pydantic import BaseModel

import db
from frontier_data import current_release_gates, latest_odds, load_upcoming, odds_movement
from models.audit_store import submit_correction
from models.frontier_model import (
    FrontierElo,
    age_adjustment,
    fatigue_adjustment,
    game_win_from_point_probability,
    game_win_from_state,
    implied_probability,
    live_match_probability,
    set_score_distribution,
    source_reliability,
    style_matchup_adjustment,
    tournament_context,
)

from .charts import fig_json
from .common import table

router = APIRouter()


# ── Betting Tools ─────────────────────────────────────────────────────────────


@router.get("/betting/gates")
def betting_gates() -> dict:
    summary, gates = current_release_gates()
    return {
        "mode": str(gates["match_winner"]["mode"]),
        "frozen_forecasts": summary["frozen_forecasts"],
        "settled_bets": summary["settled_bets"],
    }


@router.get("/betting/value")
def betting_value(min_edge: float = 3.0) -> dict:
    fixtures, _ = load_upcoming()
    odds = latest_odds()
    if fixtures.empty:
        return {"kind": "no_fixtures"}
    if odds.empty:
        return {
            "kind": "no_odds",
            "warning": (
                "No immutable odds snapshots exist yet. Configure the `MOVIODDS_API_KEY` (or "
                "`ODDS_API_IO_KEY`) repository secret and run `python scripts/odds_sync.py`; model "
                "probabilities are intentionally not presented as value without a price."
            ),
        }
    fixtures = fixtures.copy()
    # An abstained forecast is "no opinion": never present it as a value claim.
    if "Abstain" in fixtures.columns:
        fixtures = fixtures[~fixtures["Abstain"].astype(bool)].copy()
    if fixtures.empty:
        return {"kind": "no_fixtures"}
    fixtures["Model probability"] = pd.to_numeric(
        fixtures["Win %"].astype(str).str.rstrip("%"), errors="coerce"
    ) / 100.0
    merged = fixtures.merge(odds, left_on="Event Key", right_on="event_key", how="inner")
    merged = merged[merged["selection"].str.casefold() == merged["Favourite"].str.casefold()].copy()
    merged["Market probability"] = merged.apply(
        lambda r: 1.0 / r["decimal_odds"]
        if pd.notna(r["decimal_odds"]) and r["decimal_odds"] > 1
        else implied_probability(r["american_odds"])
        if pd.notna(r["american_odds"])
        else math.nan,
        axis=1,
    )
    merged["Edge"] = merged["Model probability"] - merged["Market probability"]
    merged = merged[merged["Edge"] >= min_edge / 100.0].sort_values("Edge", ascending=False)
    view = merged[
        ["Tournament", "Home", "Away", "Favourite", "Model probability", "Market probability", "Edge", "bookmaker", "observed_at"]
    ].copy()
    view["Observed at (ET)"] = view["observed_at"].map(_et_label)
    view = view.rename(columns={"bookmaker": "Bookmaker"})
    view = view[
        [
            "Tournament",
            "Home",
            "Away",
            "Favourite",
            "Model probability",
            "Market probability",
            "Edge",
            "Bookmaker",
            "Observed at (ET)",
        ]
    ]
    return {"kind": "rows", "table": table(view)}


@router.get("/betting/odds-movement")
def betting_odds_movement() -> dict:
    movement = odds_movement()
    if movement.empty:
        return {"kind": "empty"}
    movement = movement.copy()
    movement["Decimal move"] = movement["current_decimal"] - movement["opening_decimal"]

    # The raw event key is join noise; show the match it belongs to instead.
    fixtures, _ = load_upcoming()
    if not fixtures.empty:
        names = fixtures[["Event Key", "Tournament", "Home", "Away"]].drop_duplicates("Event Key")
        movement = movement.merge(names, left_on="event_key", right_on="Event Key", how="left")
    else:
        movement["Tournament"] = ""
        movement["Home"] = ""
        movement["Away"] = ""

    movement["Opening (ET)"] = movement["opening_at"].map(_et_label)
    movement["Current (ET)"] = movement["current_at"].map(_et_label)
    movement = movement.rename(
        columns={
            "bookmaker": "Bookmaker",
            "market": "Market",
            "selection": "Selection",
            "line": "Line",
            "opening_decimal": "Opening Decimal",
            "current_decimal": "Current Decimal",
            "snapshots": "Snapshots",
            "Decimal move": "Decimal Move",
        }
    )
    view = movement[
        [
            "Tournament",
            "Home",
            "Away",
            "Market",
            "Selection",
            "Line",
            "Bookmaker",
            "Opening (ET)",
            "Opening Decimal",
            "Current (ET)",
            "Current Decimal",
            "Snapshots",
            "Decimal Move",
        ]
    ]
    return {"kind": "rows", "table": table(view)}


def _eastern():
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("America/New_York")
    except Exception:  # environment without the tzdata package
        return timezone(timedelta(hours=-5))


def _et_label(value: object) -> str:
    text = str(value or "")
    if not text or text == "nan":
        return "—"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(_eastern()).strftime("%Y-%m-%d %H:%M")


@router.get("/betting/fixtures")
def betting_fixtures() -> dict:
    fixtures, _ = load_upcoming()
    if fixtures.empty:
        return {"fixtures": []}
    items = []
    for _, row in fixtures.iterrows():
        items.append(
            {
                "label": f"{row.get('Home', '')} vs {row.get('Away', '')} · {row.get('Tournament', '')}",
                "home_win_probability": float(row.get("Home Win Probability", 0.5) or 0.5),
                "event_key": str(row.get("Event Key", "")),
            }
        )
    return {"fixtures": items}


@router.get("/betting/props")
def betting_props(index: int = 0) -> dict:
    fixtures, _ = load_upcoming()
    odds = latest_odds()
    warning = (
        "Set totals, handicaps, and correct scores are research-only. The calculations below expose "
        "marginal probabilities, but placement remains blocked until exact-format settlement and "
        "point-level validation pass."
    )
    if fixtures.empty:
        return {"kind": "no_fixtures", "warning": warning}
    if index < 0 or index >= len(fixtures):
        index = 0
    row = fixtures.iloc[index]
    home_probability = float(row.get("Home Win Probability", 0.5) or 0.5)
    set_probability = 0.5 + 0.72 * (home_probability - 0.5)
    distribution = set_score_distribution(set_probability, 3)
    favorite_home = home_probability >= 0.5
    favorite_sweep = distribution["3-0"] if favorite_home else distribution["0-3"]
    favorite_minus_15 = sum(
        probability
        for score, probability in distribution.items()
        if ((int(score[0]) - int(score[-1])) >= 2 if favorite_home else (int(score[-1]) - int(score[0])) >= 2)
    )
    over_35 = sum(
        probability for score, probability in distribution.items() if sum(map(int, score.split("-"))) >= 4
    )
    prop_rows = pd.DataFrame(
        [
            {"Research market": "Favorite sweep 3–0", "Model probability": favorite_sweep},
            {"Research market": "Favorite -1.5 sets", "Model probability": favorite_minus_15},
            {"Research market": "Over 3.5 sets", "Model probability": over_35},
        ]
    )
    event_prices = odds[odds["event_key"] == row.get("Event Key")] if not odds.empty else pd.DataFrame()
    prop_prices = (
        event_prices[~event_prices["market"].str.casefold().isin({"match_winner", "h2h", "moneyline"})]
        if not event_prices.empty
        else pd.DataFrame()
    )
    return {
        "kind": "ok",
        "warning": warning,
        "prop_table": table(prop_rows),
        "prices_table": table(prop_prices) if not prop_prices.empty else None,
        "prices_caption": (
            None
            if not prop_prices.empty
            else "No archived DraftKings/non-moneyline prop snapshots are available for this event."
        ),
    }


@router.get("/betting/roi")
def betting_roi() -> dict:
    roi = db.paper_roi_by_day() if db.db_ready() else pd.DataFrame()
    if roi.empty:
        return {"kind": "empty"}
    roi = roi.copy()
    roi["month"] = roi["day"].str[:7]
    roi["day_of_month"] = pd.to_datetime(roi["day"]).dt.day
    fig = px.bar(roi, x="day", y="profit", color="profit", color_continuous_scale="RdYlGn")
    return {
        "kind": "rows",
        "chart": fig_json(fig),
        "best_day": {"day": roi.loc[roi["profit"].idxmax(), "day"], "delta": f"{roi['profit'].max():+.2f}u"},
        "worst_day": {"day": roi.loc[roi["profit"].idxmin(), "day"], "delta": f"{roi['profit'].min():+.2f}u"},
    }


# ── Model Lab ─────────────────────────────────────────────────────────────────


class MatchSimRequest(BaseModel):
    rating_a: float = 2000
    rating_b: float = 2000
    style_a: str = "Unknown"
    style_b: str = "Unknown"
    birth_a: int = 0
    birth_b: int = 0
    same_day_a: int = 0
    same_day_b: int = 0
    handed_a: str = "Unknown"
    handed_b: str = "Unknown"
    travel_a: float = 0
    travel_b: float = 0
    familiarity_a: float = 0.5
    familiarity_b: float = 0.5


@router.post("/model-lab/match")
def model_lab_match(req: MatchSimRequest) -> dict:
    model = FrontierElo(ratings={"player-a": float(req.rating_a), "player-b": float(req.rating_b)})
    age_a = age_adjustment(int(req.birth_a) or None)
    age_b = age_adjustment(int(req.birth_b) or None)
    result = model.predict(
        "player-a",
        "player-b",
        style_home=req.style_a,
        style_away=req.style_b,
        fatigue_home=fatigue_adjustment(int(req.same_day_a), float(req.travel_a)) + 0.05 * (age_a - 1.0),
        fatigue_away=fatigue_adjustment(int(req.same_day_b), float(req.travel_b)) + 0.05 * (age_b - 1.0),
        handedness_home=req.handed_a,
        handedness_away=req.handed_b,
        environment_familiarity_home=req.familiarity_a,
        environment_familiarity_away=req.familiarity_b,
    )
    p = float(result["probability_home"])
    return {
        "p_a": p,
        "p_b": 1 - p,
        "decision": "Abstain" if result["abstain"] else "Eligible for paper tracking",
        "interval_text": f"Coverage-aware interval: {result['interval_low']:.1%}–{result['interval_high']:.1%}",
        "caption": (
            f"Style adjustment: {style_matchup_adjustment(req.style_a, req.style_b):+.1%} · "
            f"coverage: {result['coverage']:.1%} · aging factors: {age_a:.3f}/{age_b:.3f}"
        ),
    }


class SetScoreRequest(BaseModel):
    p_set: float = 0.60
    best_of: int = 5


@router.post("/model-lab/set-score")
def model_lab_set_score(req: SetScoreRequest) -> dict:
    target = req.best_of // 2 + 1
    scores = set_score_distribution(req.p_set, target)
    score_df = pd.DataFrame([{"Score": score, "Probability": prob} for score, prob in scores.items()])
    fig = px.bar(
        score_df,
        x="Score",
        y="Probability",
        text=score_df["Probability"].map(lambda v: f"{v:.1%}"),
    )
    return {
        "chart": fig_json(fig),
        "note": "Exact terminal-score distribution under an independent-set assumption; correct-score betting remains research-only.",
    }


class LiveRequest(BaseModel):
    p_serve: float = 0.54
    p_receive: float = 0.49
    points_a: int = 9
    points_b: int = 9
    sets_a: int = 0
    sets_b: int = 0
    first_server: str = "A"
    timeout_for_a: bool = False


@router.post("/model-lab/live")
def model_lab_live(req: LiveRequest) -> dict:
    point_mix = 0.5 * req.p_serve + 0.5 * req.p_receive
    game_probability = game_win_from_point_probability(point_mix, int(req.points_a), int(req.points_b))
    service_aware_game = game_win_from_state(
        req.p_serve, req.p_receive, int(req.points_a), int(req.points_b), req.first_server.casefold(), req.timeout_for_a
    )
    match_probability = live_match_probability(
        req.p_serve,
        req.p_receive,
        best_of=5,
        sets_a=int(req.sets_a),
        sets_b=int(req.sets_b),
        points_a=int(req.points_a),
        points_b=int(req.points_b),
        first_server=req.first_server.casefold(),
        timeout_for_a=req.timeout_for_a,
    )
    return {
        "game_probability": game_probability,
        "service_aware_game": service_aware_game,
        "match_probability": match_probability,
        "warning": "Live wagering is blocked: no point-level production feed or measured latency is connected.",
    }


@router.get("/model-lab/gates")
def model_lab_gates() -> dict:
    summary, gates = current_release_gates()
    gate_rows = pd.DataFrame(
        [
            {"Market": name.replace("_", " ").title(), "Enabled": item["enabled"], "Mode": item["mode"]}
            for name, item in gates.items()
        ]
    )
    return {"gates_table": table(gate_rows), "summary": summary}


# ── Data Quality ──────────────────────────────────────────────────────────────


@router.get("/data-quality")
def data_quality() -> dict:
    summary, _gates = current_release_gates()

    quality_rows = None
    if db.db_ready():
        quality = db.data_quality_overview().iloc[0]
        quality_rows = table(
            pd.DataFrame(
                [
                    {
                        "Check": "Missing participant identity",
                        "Rows": int(quality["missing_identity"] or 0),
                        "Action": "Quarantine",
                    },
                    {
                        "Check": "Home/away identity collision",
                        "Rows": int(quality["identity_collisions"] or 0),
                        "Action": "Quarantine",
                    },
                    {
                        "Check": "Walkover/retired/cancelled",
                        "Rows": int(quality["nonstandard"] or 0),
                        "Action": "Exclude from standard settlement",
                    },
                ]
            )
        )

    from frontier_data import feed_age_minutes, load_upcoming

    _, generated_at = load_upcoming()
    age = feed_age_minutes(generated_at)
    feed = None
    if age is not None:
        feed = {"age_minutes": age, "status": "Fresh" if age <= 180 else "Stale"}

    source_rows = []
    for source, coverage in [
        ("ittf", "Official results, rankings, brackets"),
        ("sofascore", "Recent/live events and set scores"),
        ("flashscore", "Recent scores, rankings, H2H"),
        ("odds-api.io", "Timestamped market prices"),
        ("oddsportal", "Documented research source; connector not configured"),
        ("betexplorer", "Documented cross-check source; connector not configured"),
    ]:
        reliability = source_reliability(source)
        source_rows.append(
            {
                "Source": source,
                "Reliability": reliability["label"],
                "Score": reliability["score"],
                "Coverage": coverage,
            }
        )

    automation_rows = [
        {"Automation": "Nightly results + predictions", "Schedule": "Daily", "Configured": True},
        {"Automation": "ITTF rankings sync", "Schedule": "Monday", "Configured": True},
        {"Automation": "Odds snapshots", "Schedule": "Every 2 hours", "Configured": bool(os.getenv("ODDS_API_IO_KEY"))},
        {
            "Automation": "Discord paper pick",
            "Schedule": "After nightly refresh",
            "Configured": bool(os.getenv("DISCORD_WEBHOOK_URL")),
        },
        {
            "Automation": "Event-week email webhook",
            "Schedule": "Monday",
            "Configured": bool(os.getenv("EMAIL_WEBHOOK_URL")),
        },
    ]

    return {
        "summary": summary,
        "quality_table": quality_rows,
        "feed": feed,
        "sources_table": table(pd.DataFrame(source_rows)),
        "automation_table": table(pd.DataFrame(automation_rows)),
    }


class CorrectionRequest(BaseModel):
    entity_type: str = "player_identity"
    entity_key: str = ""
    requested_change: str = ""
    evidence_url: str = ""


@router.post("/data-quality/correction")
def data_quality_correction(req: CorrectionRequest) -> dict:
    if not req.entity_key.strip() or not req.requested_change.strip():
        return {"error": "Entity key and requested correction are required."}
    correction_id = submit_correction(
        req.entity_type, req.entity_key.strip(), req.requested_change.strip(), req.evidence_url.strip()
    )
    return {"correction_id": correction_id}