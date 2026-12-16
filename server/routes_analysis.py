"""Predict, Recent Matches, Backtesting, and World Rankings routes."""

from __future__ import annotations

import json
from collections import deque
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from fastapi import APIRouter
from pydantic import BaseModel

import db
from frontier_data import load_backtest, load_rankings, ranking_trends
from models.frontier_model import (
    FrontierElo,
    set_score_distribution,
    tournament_context,
)

from .charts import fig_json
from .common import table

router = APIRouter()

ROOT = Path(__file__).parent.parent
FLASH_DIR = ROOT / "data" / "flashscore"


# ── Predict ───────────────────────────────────────────────────────────────────


class PredictRequest(BaseModel):
    name1: str
    name2: str
    tournament: str = ""
    best_of: int = 5
    same_day_1: int = 0
    same_day_2: int = 0
    style_1: str = "Unknown"
    style_2: str = "Unknown"
    rubber_1: bool = False
    rubber_2: bool = False


@router.post("/predict")
def predict(req: PredictRequest) -> dict:
    if not db.db_ready():
        return {"db_error": "Database not built yet. Run: `python scripts/tt_build_db.py`"}

    players_df = db.all_player_names()
    name_to_slug = dict(zip(players_df["full_name"], players_df["slug"]))
    if req.name1 not in name_to_slug or req.name2 not in name_to_slug:
        return {"db_error": "Unknown player selection."}
    slug1, slug2 = name_to_slug[req.name1], name_to_slug[req.name2]
    if slug1 == slug2:
        return {"warning": "Please select two different players."}

    # Model construction ported from pages/4_Predict.py.
    h2h_df = db.h2h_matches(slug1, slug2)
    p1_matches = db.player_matches(slug1)
    p2_matches = db.player_matches(slug2)
    overall1 = db.player_record(p1_matches, slug1)[0] / len(p1_matches) if len(p1_matches) else 0.5
    overall2 = db.player_record(p2_matches, slug2)[0] / len(p2_matches) if len(p2_matches) else 0.5
    recent1 = db.recent_win_rate(slug1, 20)
    recent2 = db.recent_win_rate(slug2, 20)
    h2h_total = len(h2h_df)
    h2h_w1 = int(
        ((h2h_df["home_slug"] == slug1) & (h2h_df["winner"] == "home")).sum()
        + ((h2h_df["away_slug"] == slug1) & (h2h_df["winner"] == "away")).sum()
    ) if h2h_total else 0
    h2h_rate1 = h2h_w1 / h2h_total if h2h_total else 0.5

    model = FrontierElo(
        ratings={slug1: 2000 + 800 * (overall1 - 0.5), slug2: 2000 + 800 * (overall2 - 0.5)},
        counts={slug1: len(p1_matches), slug2: len(p2_matches)},
    )
    model.recent[slug1] = deque(([1.0] * round(recent1 * 10)) + ([0.0] * (10 - round(recent1 * 10))), maxlen=10)
    model.recent[slug2] = deque(([1.0] * round(recent2 * 10)) + ([0.0] * (10 - round(recent2 * 10))), maxlen=10)
    pair = tuple(sorted((slug1, slug2)))
    canonical_rate = h2h_rate1 if slug1 == pair[0] else 1.0 - h2h_rate1
    model.h2h[pair] = ([1] * round(canonical_rate * h2h_total)) + ([0] * (h2h_total - round(canonical_rate * h2h_total)))
    result = model.predict(
        slug1,
        slug2,
        tournament=req.tournament,
        style_home=req.style_1,
        style_away=req.style_2,
        rubber_change_home=req.rubber_1,
        rubber_change_away=req.rubber_2,
        fatigue_home=-0.018 * int(req.same_day_1),
        fatigue_away=-0.018 * int(req.same_day_2),
    )

    prob1 = float(result["probability_home"])
    prob2 = 1.0 - prob1
    margin = abs(prob1 - prob2)
    confidence = "High" if margin >= 0.15 else "Medium" if margin >= 0.07 else "Low"
    predicted_winner = req.name1 if prob1 >= prob2 else req.name2

    fig = go.Figure(
        go.Bar(
            x=[prob1 * 100, prob2 * 100],
            y=[req.name1, req.name2],
            orientation="h",
            marker_color=["#3498db" if prob1 >= prob2 else "#bdc3c7", "#3498db" if prob2 > prob1 else "#bdc3c7"],
            text=[f"{prob1:.1%}", f"{prob2:.1%}"],
            textposition="auto",
        )
    )
    fig.update_layout(xaxis=dict(range=[0, 100], title="Win probability (%)"), height=180, margin=dict(t=10, b=10))

    breakdown = pd.DataFrame(
        {
            "Factor": [f"H2H win rate ({h2h_total})", "Recent form", "Overall win rate", "Elo proxy", "Tournament tier"],
            req.name1: [f"{h2h_rate1:.1%}", f"{recent1:.1%}", f"{overall1:.1%}", f"{result['rating_home']:.0f}", str(result["tournament_tier"])],
            req.name2: [f"{1-h2h_rate1:.1%}", f"{recent2:.1%}", f"{overall2:.1%}", f"{result['rating_away']:.0f}", str(result["tournament_tier"])],
        }
    )

    set_prob1 = 0.5 + 0.72 * (prob1 - 0.5)
    score_probs = set_score_distribution(set_prob1, req.best_of // 2 + 1)
    score_df = pd.DataFrame([{"Score": score, "Probability": probability} for score, probability in score_probs.items()])

    return {
        "name1": req.name1,
        "name2": req.name2,
        "winner": predicted_winner,
        "win_probability": f"{max(prob1, prob2):.1%}",
        "confidence": confidence,
        "decision": "Abstain" if result["abstain"] else "Paper eligible",
        "caption": (
            f"{tournament_context(req.tournament)['badge']} · coverage {result['coverage']:.1%} · "
            f"interval for {req.name1}: {result['interval_low']:.1%}–{result['interval_high']:.1%}"
        ),
        "chart": fig_json(fig),
        "breakdown_table": table(breakdown),
        "score_table": table(score_df.sort_values("Probability", ascending=False)),
        "note": "Set/correct-score outputs are research-only until point-level and exact-settlement gates pass.",
    }


# ── Recent Matches ────────────────────────────────────────────────────────────


def _fmt_sets(sets: list[dict]) -> str:
    return "  ".join(f"{s.get('home','')}:{s.get('away','')}" for s in sets)


def _load_day(day_dir: Path) -> list[dict]:
    json_file = day_dir / "matches.json"
    if not json_file.exists():
        return []
    try:
        with open(json_file, encoding="utf-8") as handle:
            data = json.load(handle)
        return data.get("matches", [])
    except Exception:
        return []


@router.get("/recent")
def recent_matches(days: int = 7) -> dict:
    today = date.today()
    days = max(1, min(7, days))
    day_list = [today - timedelta(days=i) for i in range(days)]
    days_with_data = [d for d in day_list if (FLASH_DIR / d.isoformat()).exists()]

    if not days_with_data:
        return {
            "kind": "no_data",
            "warning": (
                "No Flashscore data found in `data/flashscore/`. "
                "Run the scraper: `python scripts/tt_scraper.py flash --start <date> --end <date>`"
            ),
        }

    all_rows: list[dict] = []
    for d in days_with_data:
        for m in _load_day(FLASH_DIR / d.isoformat()):
            if not m.get("score_home") and not m.get("score_away"):
                continue
            all_rows.append(
                {
                    "Date": d.isoformat(),
                    "Tournament": m.get("tournament", ""),
                    "Home": m.get("home_player", ""),
                    "Away": m.get("away_player", ""),
                    "Score": f"{m.get('score_home','')}–{m.get('score_away','')}",
                    "Sets": _fmt_sets(m.get("sets", [])),
                }
            )

    if not all_rows:
        return {"kind": "no_rows", "info": "No completed matches found in the selected range."}

    df = pd.DataFrame(all_rows)
    return {
        "kind": "ok",
        "metrics": {
            "days_loaded": len(days_with_data),
            "matches": len(df),
            "tournaments": int(df["Tournament"].nunique()),
        },
        "dates": sorted(df["Date"].unique().tolist(), reverse=True),
        "tournament_options": sorted(df["Tournament"].unique().tolist()),
        "rows": all_rows,
    }


# ── Backtesting ───────────────────────────────────────────────────────────────


def _metric_frame(payload: dict) -> dict:
    rows = []
    for label, values in payload.items():
        if not isinstance(values, dict):
            continue
        rows.append({"Segment": label, **values})
    return table(pd.DataFrame(rows)) if rows else {"columns": [], "rows": []}


BACKTEST_REPORT_PATH = ROOT / "processed" / "backtest_report.json"


@router.get("/backtesting")
def backtesting() -> dict:
    """Backtest results are precomputed offline (scripts/tt_backtest.py, run by
    the scheduled GitHub Action). This route only reads the archived report —
    the resource-intensive replay never runs inside the server."""
    try:
        precomputed = json.loads(BACKTEST_REPORT_PATH.read_text(encoding="utf-8"))
    except Exception:
        precomputed = {}
    summary = precomputed.get("summary") or {}
    buckets = precomputed.get("buckets") or []
    if not summary or not buckets:
        return {
            "pending": True,
            "message": (
                "No backtest report has been published yet. Results are precomputed by the "
                "scheduled GitHub Action (.github/workflows/backtest.yml); you can also run "
                "`python -X utf8 scripts/tt_backtest.py` locally."
            ),
        }

    by_bucket = pd.DataFrame(buckets)
    view = by_bucket.copy()
    view["accuracy"] = (view["accuracy"] * 100).round(1).astype(str) + "%"
    view["brier"] = view["brier"].round(4)
    view["log_loss"] = view["log_loss"].round(4)
    view["coverage"] = (view["coverage"] * 100).round(1).astype(str) + "%"
    bucket_table = table(view.rename(columns={"bucket": "Confidence"}))

    fig_acc = px.bar(
        by_bucket,
        x="bucket",
        y="accuracy",
        labels={"bucket": "Confidence", "accuracy": "Accuracy"},
        text=by_bucket["accuracy"].map(lambda x: f"{x*100:.1f}%"),
    )
    fig_acc.update_yaxes(range=[0, 1])
    fig_acc.update_layout(margin=dict(t=10, b=10), height=320)

    fig_brier = px.bar(
        by_bucket,
        x="bucket",
        y="brier",
        labels={"bucket": "Confidence", "brier": "Brier"},
        text=by_bucket["brier"].map(lambda x: f"{x:.4f}"),
    )
    fig_brier.update_layout(margin=dict(t=10, b=10), height=320)

    report = load_backtest()
    payload: dict = {
        "pending": False,
        "generated_at": precomputed.get("generated_at", ""),
        "window_days": precomputed.get("window_days", 180),
        "summary": {
            "matches": summary.get("matches", 0),
            "accuracy": summary.get("accuracy", 0.0),
            "brier": summary.get("brier", 0.0),
            "log_loss": summary.get("log_loss", 0.0),
            "coverage": summary.get("coverage", 0.0),
            "method": summary.get("method", ""),
            "evaluation_start": summary.get("evaluation_start", ""),
            "ece": summary.get("ece", 0.0),
            "quarantined_rows_excluded": summary.get("quarantined_rows_excluded", 0),
        },
        "accuracy_chart": fig_json(fig_acc),
        "brier_chart": fig_json(fig_brier),
        "bucket_table": bucket_table,
        "report": None,
    }
    if report:
        payload["report"] = {
            "by_tournament_tier": _metric_frame(report.get("by_tournament_tier", {})),
            "by_source": _metric_frame(report.get("by_source", {})),
            "by_top_tournament": _metric_frame(report.get("by_top_tournament", {})),
            "robustness_excluding_tier4": report.get("robustness_excluding_tier4", {}),
            "candidate_comparison": _metric_frame(report.get("candidate_comparison", {})),
        }
    return payload


# ── World Rankings ────────────────────────────────────────────────────────────


@router.get("/rankings")
def rankings() -> dict:
    rankings_df, metadata = load_rankings()
    payload: dict = {"official": False}

    if not rankings_df.empty:
        trends = ranking_trends()
        view = rankings_df.copy()
        if not trends.empty:
            parts = []
            for cat in view["category"].dropna().unique():
                parts.append(
                    view[view["category"] == cat].merge(
                        trends[trends["category"] == cat][["stable_id", "previous_rank"]],
                        on="stable_id",
                        how="left",
                    )
                )
            view = pd.concat(parts)
            view["Trend"] = view.apply(
                lambda row: "↑"
                if pd.notna(row["previous_rank"]) and row["rank"] < row["previous_rank"]
                else "↓"
                if pd.notna(row["previous_rank"]) and row["rank"] > row["previous_rank"]
                else "—",
                axis=1,
            )
        else:
            view["Trend"] = "—"

        payload["official"] = True
        payload["categories"] = sorted(str(c) for c in rankings_df["category"].dropna().unique())
        payload["observed"] = str(metadata.get("observed_at", ""))[:16].replace("T", " ")
        payload["count"] = len(view)
        payload["rows"] = [
            {
                "category": str(row["category"]),
                "rank": row["rank"],
                "trend": row["Trend"],
                "player": str(row["player"]),
                "country": row.get("country"),
                "points": row.get("points"),
            }
            for _, row in view.iterrows()
        ]
        chart = rankings_df.copy()
        chart["points"] = pd.to_numeric(chart["points"], errors="coerce")
        fig = px.scatter(
            chart.dropna(subset=["points"]),
            x="rank",
            y="points",
            color="category",
            hover_name="player",
            labels={"rank": "World rank", "points": "ITTF points", "category": "Category"},
        )
        fig.update_xaxes(autorange="reversed")
        payload["distribution_chart"] = fig_json(fig)
    else:
        payload["fallback_empty"] = False
        fallback = db.top_players_current_year(n=100, min_matches=4) if db.db_ready() else pd.DataFrame()
        if fallback.empty:
            payload["fallback_empty"] = True
        else:
            fallback.insert(0, "Provisional rank", range(1, len(fallback) + 1))
            payload["fallback_table"] = table(
                fallback[["Provisional rank", "full_name", "wins", "losses", "matches", "win_pct"]].rename(
                    columns={
                        "full_name": "Player",
                        "wins": "Wins",
                        "losses": "Losses",
                        "matches": "Matches",
                        "win_pct": "Win %",
                    }
                )
            )

    backtest = load_backtest()
    elo_rows = backtest.get("elo_leaderboard", []) if isinstance(backtest, dict) else []
    if elo_rows:
        elo = pd.DataFrame(elo_rows)
        elo["Elo rank"] = range(1, len(elo) + 1)
        elo["Player"] = elo["slug"].map(db.slug_to_full_name)
        if not rankings_df.empty:
            official = rankings_df.copy()
            official["slug"] = (
                official["player"]
                .astype(str)
                .str.casefold()
                .str.replace(r"[^a-z0-9]+", "-", regex=True)
                .str.strip("-")
            )
            official_best = official.sort_values("rank").drop_duplicates("slug")[["slug", "rank"]]
            elo = elo.merge(official_best, on="slug", how="left").rename(columns={"rank": "Official rank"})
        else:
            elo["Official rank"] = pd.NA
        payload["elo_table"] = table(
            elo[["Elo rank", "Player", "elo", "Official rank", "matches"]].rename(
                columns={"elo": "Replay Elo", "matches": "Replay matches"}
            )
        )
    else:
        payload["elo_table"] = None
    return payload