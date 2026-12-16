"""Fetch finished MoviOdds results for the leagues only MoviOdds covers.

SofaScore — the only historical results feed for Setka Cup, Czech Liga Pro,
TT Cup and TT Elite — has been Cloudflare-blocked since June 2026, so tt.db
went stale for exactly the leagues the MoviOdds fixture ingestion now predicts.
The MoviOdds /results endpoint carries finished matches with per-set scores
for those leagues; this script writes raw day files (data/moviodds/<date>/
results.json) that scripts/tt_processor.py ingests like any other source.

Player slugs are resolved here against the committed roster (processed/
players.csv, falling back to tt.db) so the rebuilt matches table carries
identities the model can use.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import requests

from scripts.moviodds_fixtures import MOVIODDS_LEAGUES, NameResolver, load_api_key

RESULTS_URL = "https://moviodds.com/results"


def fetch_results(session: requests.Session, api_key: str) -> list[dict]:
    response = session.get(
        RESULTS_URL,
        params={"sport": "table_tennis"},
        headers={"X-API-Key": api_key},
        timeout=60,
    )
    if response.status_code != 200:
        raise RuntimeError(f"MoviOdds results request failed with HTTP {response.status_code}")
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise RuntimeError("MoviOdds returned an unexpected results response")
    return [row for row in payload["results"] if isinstance(row, dict)]


def group_results(
    results: list[dict],
    now: datetime,
    days: int,
    resolve,
) -> tuple[dict[str, list[dict]], dict]:
    """Keep finished, supported-league results inside the window, slug-resolved."""
    leagues = {league.casefold() for league in MOVIODDS_LEAGUES}
    cutoff = now - timedelta(days=days)
    by_date: dict[str, list[dict]] = {}
    stats = {"kept": 0, "league": 0, "status": 0, "window": 0}
    for row in results:
        if str(row.get("league", "")).casefold() not in leagues:
            stats["league"] += 1
            continue
        if str(row.get("status", "")) != "finished":
            stats["status"] += 1
            continue
        try:
            finished = datetime.fromisoformat(str(row.get("finished_at", "")).replace("Z", "+00:00"))
        except ValueError:
            stats["window"] += 1
            continue
        if finished.tzinfo is None:
            finished = finished.replace(tzinfo=timezone.utc)
        if not (cutoff <= finished <= now + timedelta(hours=1)):
            stats["window"] += 1
            continue
        home = str(row.get("home", "")).strip()
        away = str(row.get("away", "")).strip()
        if not home or not away:
            stats["status"] += 1
            continue
        by_date.setdefault(finished.date().isoformat(), []).append(
            {
                "fixture_id": str(row.get("fixture_id", "")),
                "home": home,
                "away": away,
                "league": row.get("league", ""),
                "final_score": row.get("final_score", ""),
                "periods": row.get("periods", []),
                "finished_at": finished.strftime("%Y-%m-%d %H:%M:%S"),
                "home_slug": resolve(home),
                "away_slug": resolve(away),
            }
        )
        stats["kept"] += 1
    return by_date, stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch MoviOdds finished results as raw day files")
    parser.add_argument("--days", type=int, default=90, help="Keep results finished within this many days")
    parser.add_argument("--out", default=str(ROOT / "data" / "moviodds"), help="Raw data root")
    parser.add_argument("--env-file", default=None, help="Optional .env file with MOVIODDS_API_KEY")
    parser.add_argument("--dry-run", action="store_true", help="Report counts without writing files")
    args = parser.parse_args()

    api_key = load_api_key(args.env_file)
    if not api_key:
        raise SystemExit("MOVIODDS_API_KEY is not configured")

    players_csv = ROOT / "processed" / "players.csv"
    db_path = ROOT / "processed" / "tt.db"
    if players_csv.exists():
        resolver = NameResolver.from_players_csv(players_csv)
    elif db_path.exists():
        import sqlite3

        resolver = NameResolver.from_db(sqlite3.connect(str(db_path)))
    else:
        resolver = NameResolver([])

    now = datetime.now(timezone.utc)
    with requests.Session() as session:
        results = fetch_results(session, api_key)
    by_date, stats = group_results(results, now, max(1, int(args.days)), resolver.slug_for)

    resolved = sum(
        1 for rows in by_date.values() for row in rows if row["home_slug"] and row["away_slug"]
    )
    print(
        f"MoviOdds results: {stats['kept']} finished matches across {len(by_date)} days "
        f"({resolved} with both slugs resolved); skipped {stats['league']} other leagues, "
        f"{stats['status']} unfinished/nameless, {stats['window']} outside the window"
    )
    if args.dry_run:
        print("Dry run: no files written.")
        return

    out_root = Path(args.out)
    for day, rows in sorted(by_date.items()):
        day_dir = out_root / day
        day_dir.mkdir(parents=True, exist_ok=True)
        (day_dir / "results.json").write_text(
            json.dumps({"date": day, "results": rows}, ensure_ascii=False), encoding="utf-8"
        )
    print(f"  ✓ Written {len(by_date)} day directories → {out_root}")


if __name__ == "__main__":
    main()