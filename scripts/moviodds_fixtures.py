"""Upcoming fixtures from the MoviOdds Bet365 board.

SofaScore — the only fixture source covering Setka Cup, Czech Liga Pro,
TT Cup and TT Elite — has been Cloudflare-blocked since June 2026, while
Flashscore carries only ITTF/WTT events. The MoviOdds board is the one
remaining source for those leagues and is also the odds provider the
archive sync uses, so building fixtures from it is what lets frozen
predictions and archived prices finally meet.

Board participant strings are kept verbatim in the fixture rows because
scripts/odds_sync.py joins board matches to fixtures on those exact
names; tt.db slugs are resolved separately (full slug name, then
surname+initials) so the model sees real form data for these players.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import sys
import unicodedata
from typing import Callable, Iterable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import requests

from models.frontier_model import canonical_event_key
from scripts.odds_sync import MOVIODDS_LEAGUES, _fixture_time, _moviodds_board, normalize_moviodds

DB_PATH = ROOT / "processed" / "tt.db"


def _fold(value: object) -> str:
    """Accent- and case-insensitive comparison form for player names."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.casefold().split())


def load_api_key(env_file: str | os.PathLike[str] | None = None) -> str:
    """Read MOVIODDS_API_KEY from the environment, falling back to a .env file."""
    key = os.getenv("MOVIODDS_API_KEY", "").strip()
    if key:
        return key
    path = Path(env_file) if env_file else ROOT / ".env"
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        name, sep, value = line.partition("=")
        if sep and name.strip() == "MOVIODDS_API_KEY":
            return value.strip().strip('"').strip("'")
    return ""


class NameResolver:
    """Maps MoviOdds board names ("Adam Kral") onto tt.db player slugs."""

    def __init__(self, players: Iterable[tuple[object, object]]):
        self._full: dict[str, str] = {}
        self._initials: dict[tuple[str, str], list[str]] = defaultdict(list)
        for name, slug in players:
            slug = str(slug).strip()
            if not slug:
                continue
            self._full.setdefault(_fold(slug.replace("-", " ")), slug)
            parts = _fold(name).replace(".", " ").split()
            if len(parts) >= 2:
                initials = "".join(part[0] for part in parts[1:])
                self._initials[(parts[0], initials)].append(slug)
        self.stats: Counter[str] = Counter()

    @classmethod
    def from_db(cls, conn: sqlite3.Connection) -> "NameResolver":
        return cls(
            conn.execute("SELECT name, slug FROM players WHERE slug IS NOT NULL AND slug <> ''")
        )

    @classmethod
    def from_players_csv(cls, path: Path) -> "NameResolver":
        import csv

        with open(path, newline="", encoding="utf-8") as handle:
            return cls(((row.get("name", ""), row.get("slug", "")) for row in csv.DictReader(handle)))

    def slug_for(self, board_name: str) -> str:
        parts = _fold(board_name).split()
        if not parts:
            self.stats["unmatched"] += 1
            return ""
        folded = " ".join(parts)
        if folded in self._full:
            self.stats["full"] += 1
            return self._full[folded]
        if len(parts) >= 2:
            reversed_name = " ".join([parts[-1], *parts[:-1]])
            if reversed_name in self._full:
                self.stats["full"] += 1
                return self._full[reversed_name]
            candidates: list[str] = []
            for surname, initials in (
                (parts[0], "".join(part[0] for part in parts[1:])),
                (parts[-1], "".join(part[0] for part in parts[:-1])),
            ):
                candidates.extend(self._initials.get((surname, initials), []))
            unique = list(dict.fromkeys(candidates))
            if len(unique) == 1:
                self.stats["initials"] += 1
                return unique[0]
            if unique:
                # Same surname+initials on several players: never guess.
                self.stats["ambiguous"] += 1
                return ""
        self.stats["unmatched"] += 1
        return ""


def fixture_rows(
    board: list[dict],
    resolver: NameResolver,
    now: datetime,
    days_ahead: int = 7,
) -> list[dict]:
    """Convert board matches into tt_precompute fixture rows (pre-match only)."""
    cutoff = now + timedelta(days=days_ahead)
    leagues = {_fold(league) for league in MOVIODDS_LEAGUES}
    rows: list[dict] = []
    seen_ids: set[str] = set()
    seen_pairs: set[tuple[str, str, str, str, str]] = set()
    for match in board:
        match_id = str(match.get("id") or "").strip()
        if not match_id or match_id in seen_ids:
            continue
        league = str(match.get("league") or "").strip()
        if _fold(league) not in leagues:
            continue
        if match.get("in_play") is not False:
            continue
        start = _fixture_time(match.get("kickoff_utc"))
        if start is None or start.tzinfo is None:
            continue
        if start <= now or start > cutoff:
            continue
        home = str(match.get("home") or "").strip()
        away = str(match.get("away") or "").strip()
        if not home or not away or _fold(home) == _fold(away):
            continue
        seen_ids.add(match_id)
        pair_key = (_fold(league), _fold(home), _fold(away), start.date().isoformat(), start.strftime("%H:%M"))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        rows.append(
            {
                "match_id": f"moviodds_{match_id}",
                "tournament": league,
                "home_player": home,
                "away_player": away,
                "home_slug": resolver.slug_for(home),
                "away_slug": resolver.slug_for(away),
                "home_ranking": "",
                "away_ranking": "",
                "time": start.strftime("%Y-%m-%d %H:%M:%S"),
                "_date": start.date().isoformat(),
                "_source": "moviodds",
            }
        )
    return rows


def quote_rows(board: list[dict], fixtures: list[dict], now: datetime) -> list[dict]:
    """Join this very board to its fixtures using the existing pregame archive contract."""
    archive_fixtures = [
        {
            "Event Key": canonical_event_key(row["time"], row["home_player"], row["away_player"], row["tournament"]),
            "Date": row["_date"],
            "Time": row["time"][11:16],
            "Tournament": row["tournament"],
            "Home": row["home_player"],
            "Away": row["away_player"],
        }
        for row in fixtures
    ]
    rows, _ = normalize_moviodds(board, archive_fixtures, now.isoformat())
    return rows


def fetch_rows(
    api_key: str,
    days_ahead: int = 7,
    db_path: str | os.PathLike[str] = DB_PATH,
    now: datetime | None = None,
    *,
    on_board: Callable[[list[dict], list[dict], datetime], None] | None = None,
) -> tuple[list[dict], Counter[str]]:
    """Fetch one live board; optionally consume its quotes along with its fixture rows."""
    with requests.Session() as session:
        board = _moviodds_board(session, api_key)
    observed = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    conn = sqlite3.connect(str(db_path))
    try:
        resolver = NameResolver.from_db(conn)
        rows = fixture_rows(board, resolver, observed, days_ahead)
    finally:
        conn.close()
    if on_board is not None:
        on_board(board, rows, observed)
    return rows, resolver.stats


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Preview MoviOdds board fixtures")
    parser.add_argument("--days-ahead", type=int, default=7)
    parser.add_argument("--db", default=str(DB_PATH), help="Path to tt.db for name resolution")
    parser.add_argument("--env-file", default=None, help="Optional .env file with MOVIODDS_API_KEY")
    parser.add_argument(
        "--out",
        default=None,
        help="Optional path to write the fixture rows as JSON (default: print a summary only)",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    api_key = load_api_key(args.env_file)
    if not api_key:
        raise SystemExit("MOVIODDS_API_KEY is not configured")
    rows, stats = fetch_rows(api_key, days_ahead=max(0, int(args.days_ahead)), db_path=args.db)
    resolved = sum(1 for row in rows if row["home_slug"] and row["away_slug"])
    print(
        f"MoviOdds board: {len(rows)} pre-match fixtures within the window, "
        f"{resolved} with both players resolved"
    )
    print(
        f"  slug resolution: {stats['full']} full-name, {stats['initials']} surname+initials, "
        f"{stats['ambiguous']} ambiguous, {stats['unmatched']} unmatched"
    )
    if args.out:
        import json

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  ✓ Written → {out_path}")


if __name__ == "__main__":
    main()