"""Player Stats, Head to Head, and Tournaments routes."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from fastapi import APIRouter, HTTPException

import db
from frontier_data import load_rankings
from models.elo_model import expected_score, new_rating
from models.frontier_model import tournament_context

from .charts import fig_json
from .common import table

router = APIRouter()


def _player_map() -> dict[str, str]:
    players_df = db.all_player_names()
    return dict(zip(players_df["full_name"], players_df["slug"]))


def _slug_to_name() -> dict[str, str]:
    players_df = db.all_player_names()
    return dict(zip(players_df["slug"], players_df["full_name"]))


def _require_db() -> None:
    if not db.db_ready():
        raise HTTPException(status_code=409, detail="Database not built yet. Run: python scripts/tt_build_db.py")


def _score_series(home: pd.Series, away: pd.Series) -> pd.Series:
    """Set-score strings like '3–1'. Set counts are whole numbers, so format
    as ints (missing sets count as 0) instead of floats like '3.0–1.0'."""
    return (
        home.fillna(0).astype(int).astype(str)
        + "–"
        + away.fillna(0).astype(int).astype(str)
    )


@router.get("/players")
def player_list() -> dict:
    _require_db()
    players_df = db.all_player_names()
    return {
        "players": [
            {"name": str(name), "slug": str(slug)}
            for name, slug in zip(players_df["full_name"], players_df["slug"])
        ]
    }


@router.get("/players/top100")
def players_top100() -> dict:
    from datetime import date

    _require_db()
    top100 = db.top_players_current_year()
    latest_date = db.current_year_latest_date()
    if top100.empty:
        return {"empty": True}
    display_cols = ["full_name", "name", "wins", "losses", "matches", "win_pct"]
    renamed = top100[display_cols].rename(
        columns={
            "full_name": "Full Name",
            "name": "Name",
            "wins": "Wins",
            "losses": "Losses",
            "matches": "Matches",
            "win_pct": "Win %",
        }
    )
    return {
        "empty": False,
        "year": date.today().year,
        "latest_date": latest_date,
        "table": table(renamed),
    }


@router.get("/players/{slug}")
def player_detail(slug: str) -> dict:
    _require_db()
    df = db.player_matches(slug)
    if df.empty:
        return {"empty": True}

    name = _slug_to_name().get(slug, slug)
    wins, losses = db.player_record(df, slug)
    total = wins + losses
    win_pct = wins / total * 100 if total else 0

    team_event_mask = df["tournament_name"].str.contains(
        "world championship|olympic|team", case=False, na=False
    )
    team_df = df[team_event_mask]
    team_wins, team_losses = db.player_record(team_df, slug) if not team_df.empty else (0, 0)
    team_caption = (
        f"National/team-event record proxy: {team_wins}–{team_losses} · "
        "Style: Unknown (point/rally features are not available for evidence-based classification)"
    )

    final_rows = df[df["round_name"].astype(str).str.contains(r"\bfinal\b", case=False, regex=True, na=False)]
    final_wins = int(
        (((final_rows["home_slug"] == slug) & (final_rows["winner"] == "home"))
        | ((final_rows["away_slug"] == slug) & (final_rows["winner"] == "away"))).sum()
    )

    rankings, _ = load_rankings()
    peak_rank = None
    if not rankings.empty:
        slug_guess = (
            rankings["player"]
            .astype(str)
            .str.casefold()
            .str.replace(r"[^a-z0-9]+", "-", regex=True)
            .str.strip("-")
        )
        ranks = pd.to_numeric(rankings.loc[slug_guess == slug, "rank"], errors="coerce").dropna()
        peak_rank = int(ranks.min()) if not ranks.empty else None
    finals_caption = (
        f"Recorded finals won: {final_wins} · peak synced ITTF rank: {peak_rank if peak_rank else 'not resolved'}"
    )

    tier_rows = df.copy()
    tier_rows["Competition tier"] = tier_rows["tournament_name"].map(
        lambda name: tournament_context(str(name))["badge"]
    )
    tier_rows["Won"] = (
        ((tier_rows["home_slug"] == slug) & (tier_rows["winner"] == "home"))
        | ((tier_rows["away_slug"] == slug) & (tier_rows["winner"] == "away"))
    )
    tier_record = tier_rows.groupby("Competition tier")["Won"].agg(Matches="size", Wins="sum").reset_index()
    tier_record["Win %"] = 100.0 * tier_record["Wins"] / tier_record["Matches"]

    # ── Rating history and rolling form ──────────────────────────────────────
    chronological = df.sort_values("date").copy()
    rating = 2000.0
    ratings: list[float] = []
    outcomes: list[int] = []
    for row in chronological.itertuples(index=False):
        won = (row.home_slug == slug and row.winner == "home") or (
            row.away_slug == slug and row.winner == "away"
        )
        exp = expected_score(rating, 2000.0)
        rating = new_rating(rating, 1.0 if won else 0.0, exp, 28.0)
        ratings.append(rating)
        outcomes.append(int(won))
    chronological["Elo"] = ratings
    chronological["Won"] = outcomes
    chronological["date_dt"] = pd.to_datetime(chronological["date"], errors="coerce")
    form = (
        chronological.dropna(subset=["date_dt"])
        .set_index("date_dt")["Won"]
        .rolling("90D", min_periods=1)
        .mean()
        .mul(100)
    )
    form_df = form.reset_index(name="Rolling 90-day win %")

    fig_elo = px.line(chronological, x="date", y="Elo", title="Opponent-neutral Elo trajectory")
    fig_form = px.line(form_df, x="date_dt", y="Rolling 90-day win %", title="Three-month form")

    # ── Wins & losses by year ────────────────────────────────────────────────
    yr = db.player_wins_by_year(slug)
    fig = go.Figure()
    fig.add_bar(x=yr["year"], y=yr["wins"], name="Wins", marker_color="#2ecc71")
    fig.add_bar(x=yr["year"], y=yr["losses"], name="Losses", marker_color="#e74c3c")
    fig.update_layout(
        barmode="group",
        margin=dict(t=10, b=10),
        height=300,
        legend=dict(orientation="h", y=1.05),
    )

    # ── Top opponents ────────────────────────────────────────────────────────
    df["opponent_name"] = df.apply(
        lambda r: r["away_name"] if r["home_slug"] == slug else r["home_name"], axis=1
    )
    top_opp = df["opponent_name"].value_counts().head(10).reset_index()
    top_opp.columns = ["Opponent", "Matches"]

    # ── Recent 30 matches ────────────────────────────────────────────────────
    recent = df.head(30).copy()
    recent["Result"] = recent.apply(
        lambda r: "✅ Win"
        if ((r["home_slug"] == slug and r["winner"] == "home") or (r["away_slug"] == slug and r["winner"] == "away"))
        else "❌ Loss",
        axis=1,
    )
    recent["Score"] = _score_series(recent["home_sets_won"], recent["away_sets_won"])
    recent["Opponent"] = recent.apply(
        lambda r: r["away_name"] if r["home_slug"] == slug else r["home_name"], axis=1
    )
    recent["Side"] = recent.apply(lambda r: "Home" if r["home_slug"] == slug else "Away", axis=1)
    recent_table = (
        recent[["date", "Result", "Opponent", "Side", "Score", "tournament_name"]]
        .rename(columns={"date": "Date", "tournament_name": "Tournament"})
    )

    return {
        "empty": False,
        "name": name,
        "metrics": {
            "total": total,
            "wins": wins,
            "losses": losses,
            "win_pct": f"{win_pct:.1f}%",
        },
        "team_caption": team_caption,
        "finals_caption": finals_caption,
        "tier_table": table(tier_record),
        "elo_chart": fig_json(fig_elo),
        "form_chart": fig_json(fig_form),
        "elo_caption": (
            "The profile Elo is an opponent-neutral history visualization; official/ranking-calibrated "
            "replay ratings live in the model audit."
        ),
        "year_chart": fig_json(fig),
        "top_opponents": table(top_opp),
        "recent_table": table(recent_table),
    }


@router.get("/h2h")
def head_to_head(slug1: str, slug2: str) -> dict:
    _require_db()
    names = _slug_to_name()
    name1 = names.get(slug1, slug1)
    name2 = names.get(slug2, slug2)
    if slug1 == slug2:
        return {"error": "Please select two different players."}

    df = db.h2h_matches(slug1, slug2)
    if df.empty:
        return {"empty": True, "name1": name1, "name2": name2}

    w1 = int(
        ((df["home_slug"] == slug1) & (df["winner"] == "home")).sum()
        + ((df["away_slug"] == slug1) & (df["winner"] == "away")).sum()
    )
    w2 = len(df) - w1

    home_margin = df["home_sets_won"].fillna(0) - df["away_sets_won"].fillna(0)
    df["p1_set_margin"] = home_margin.where(df["home_slug"] == slug1, -home_margin)
    caption = (
        f"Average set margin for {name1}: {df['p1_set_margin'].mean():+.2f} · "
        f"Latest meeting: {df['date'].max()}"
    )

    fig_donut = go.Figure(
        go.Pie(
            labels=[name1, name2],
            values=[w1, w2],
            hole=0.55,
            marker_colors=["#3498db", "#e67e22"],
        )
    )
    fig_donut.update_layout(
        height=260, margin=dict(t=10, b=10), legend=dict(orientation="h", y=-0.05)
    )

    df["year"] = df["date"].str[:4]
    df["winner_name"] = df.apply(
        lambda r: name1
        if ((r["home_slug"] == slug1 and r["winner"] == "home") or (r["away_slug"] == slug1 and r["winner"] == "away"))
        else name2,
        axis=1,
    )
    yr = df.groupby(["year", "winner_name"]).size().reset_index(name="wins")
    fig_yr = px.bar(
        yr,
        x="year",
        y="wins",
        color="winner_name",
        barmode="group",
        color_discrete_map={name1: "#3498db", name2: "#e67e22"},
        labels={"year": "", "wins": "Wins", "winner_name": ""},
    )
    fig_yr.update_layout(height=280, margin=dict(t=10, b=10), legend=dict(orientation="h", y=1.05))

    breakdown = (
        df.groupby("tournament_name")
        .agg(Matches=("winner", "size"), Avg_set_margin=("p1_set_margin", "mean"))
        .sort_values("Matches", ascending=False)
        .head(15)
        .reset_index()
    )
    breakdown["Player 1 wins"] = breakdown["tournament_name"].map(
        df[df["winner_name"] == name1].groupby("tournament_name").size()
    ).fillna(0).astype(int)
    breakdown_table = breakdown.rename(
        columns={"tournament_name": "Tournament", "Avg_set_margin": "Avg set margin"}
    )

    display = df.copy()
    display["Winner"] = display["winner_name"]
    display["Score"] = _score_series(display["home_sets_won"], display["away_sets_won"])
    display["Home"] = display["home_name"]
    display["Away"] = display["away_name"]
    history_table = (
        display[["date", "Home", "Away", "Score", "Winner", "tournament_name"]]
        .rename(columns={"date": "Date", "tournament_name": "Tournament"})
    )

    return {
        "empty": False,
        "name1": name1,
        "name2": name2,
        "w1": w1,
        "w2": w2,
        "total": len(df),
        "caption": caption,
        "donut_chart": fig_json(fig_donut),
        "year_chart": fig_json(fig_yr),
        "breakdown_table": table(breakdown_table),
        "history_table": table(history_table),
    }


@router.get("/tournaments")
def tournament_list() -> dict:
    _require_db()
    all_t = db.all_tournament_names()
    return {
        "tournaments": [
            {
                "name": str(name),
                "count": int(count),
                "first_date": str(first),
                "last_date": str(last),
            }
            for name, count, first, last in zip(
                all_t["tournament_name"], all_t["match_count"], all_t["first_date"], all_t["last_date"]
            )
        ]
    }


@router.get("/tournaments/matches")
def tournament_matches(name: str, page: int = 1) -> dict:
    _require_db()
    all_t = db.all_tournament_names()
    meta = all_t[all_t["tournament_name"] == name]
    if meta.empty:
        return {"empty": True}
    meta = meta.iloc[0]

    # Lean read of only the columns this page renders (db.tournament_matches
    # does SELECT *); huge tournaments like TT Cup have 700k+ rows.
    df = pd.read_sql(
        "SELECT date, home_name, away_name, winner, home_sets_won, away_sets_won "
        "FROM matches WHERE tournament_name = ? "
        f"AND {db.ENDED_STATUS_SQL} ORDER BY date DESC",
        db.get_conn(),
        params=[name],
    )
    if df.empty:
        return {"empty": True}

    df["year"] = df["date"].str[:4]
    yr = df.groupby("year").size().reset_index(name="matches")
    fig = px.bar(yr, x="year", y="matches", labels={"year": "", "matches": "Matches"})
    fig.update_xaxes(dtick=1, tickformat="d")
    # Extra height and bottom margin so the year tick labels are not clipped.
    fig.update_layout(height=340, margin=dict(t=10, b=48))

    home_wins = df[df["winner"] == "home"][["home_name"]].rename(columns={"home_name": "player"})
    away_wins = df[df["winner"] == "away"][["away_name"]].rename(columns={"away_name": "player"})
    top = pd.concat([home_wins, away_wins])["player"].value_counts().head(10).reset_index()
    top.columns = ["Player", "Wins"]

    page_size = 50
    total_pages = max(1, (len(df) - 1) // page_size + 1)
    page = max(1, min(page, total_pages))
    start = (page - 1) * page_size
    chunk = df.iloc[start : start + page_size].copy()
    # Score/Winner strings only for the visible page — row-wise apply across
    # the full table was the main bottleneck on large tournaments.
    chunk["Score"] = _score_series(chunk["home_sets_won"], chunk["away_sets_won"])
    chunk["Winner"] = chunk.apply(
        lambda r: r["home_name"] if r["winner"] == "home" else r["away_name"], axis=1
    )
    caption = f"Showing {start+1}–{min(start+page_size, len(df))} of {len(df):,}"
    chunk_table = (
        chunk[["date", "home_name", "away_name", "Score", "Winner"]]
        .rename(columns={"date": "Date", "home_name": "Home", "away_name": "Away"})
    )

    return {
        "empty": False,
        "metrics": {
            "total": len(df),
            "first_date": str(meta["first_date"]),
            "last_date": str(meta["last_date"]),
        },
        "year_chart": fig_json(fig),
        "top_players": table(top),
        "page": page,
        "total_pages": total_pages,
        "caption": caption,
        "matches_table": table(chunk_table),
    }