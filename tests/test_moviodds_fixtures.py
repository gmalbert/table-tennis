from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import moviodds_fixtures


def board_match(
    match_id: str,
    league: str = "Setka Cup",
    home: str = "Adam Kral",
    away: str = "Volodymyr Panasenko",
    kickoff: str = "2026-12-16T01:25:00Z",
    in_play: bool = False,
) -> dict:
    return {
        "id": match_id,
        "league": league,
        "home": home,
        "away": away,
        "kickoff_utc": kickoff,
        "in_play": in_play,
    }


class StubResolver:
    def __init__(self) -> None:
        self.stats: Counter[str] = Counter()

    def slug_for(self, board_name: str) -> str:
        return f"slug-{board_name.split()[-1].lower()}"


NOW = datetime(2026, 12, 15, 20, 0, 0, tzinfo=timezone.utc)


class FixtureRowTests(unittest.TestCase):
    def rows(self, board: list[dict], days_ahead: int = 7) -> list[dict]:
        return moviodds_fixtures.fixture_rows(board, StubResolver(), NOW, days_ahead)

    def test_valid_prematch_match_becomes_fixture_row(self) -> None:
        rows = self.rows([board_match("206263744")])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["match_id"], "moviodds_206263744")
        self.assertEqual(row["tournament"], "Setka Cup")
        self.assertEqual(row["home_player"], "Adam Kral")
        self.assertEqual(row["away_player"], "Volodymyr Panasenko")
        self.assertEqual(row["home_slug"], "slug-kral")
        self.assertEqual(row["time"], "2026-12-16 01:25:00")
        self.assertEqual(row["_date"], "2026-12-16")
        self.assertEqual(row["_source"], "moviodds")

    def test_filters_apply(self) -> None:
        board = [
            board_match("1", in_play=True),  # live match
            board_match("2", kickoff="2026-12-15T19:00:00Z"),  # already started
            board_match("3", kickoff=(NOW + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")),  # beyond window
            board_match("4", league="ITTF Champions League"),  # league MoviOdds does not price here
            board_match("5", home="Same Player", away="same player"),  # identical participants
            board_match("6", home="", away="Someone"),  # missing participant
            board_match("", home="Adam Kral", away="Volodymyr Panasenko"),  # no board id
        ]
        self.assertEqual(self.rows(board), [])

    def test_duplicate_board_entries_are_deduplicated(self) -> None:
        rows = self.rows([board_match("7"), board_match("7")])
        self.assertEqual(len(rows), 1)

    def test_only_supported_leagues_pass(self) -> None:
        rows = self.rows(
            [board_match(str(index), league=league) for index, league in enumerate(moviodds_fixtures.MOVIODDS_LEAGUES)]
        )
        self.assertEqual(len(rows), len(moviodds_fixtures.MOVIODDS_LEAGUES))


class NameResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE players (name TEXT, slug TEXT)")
        self.conn.executemany(
            "INSERT INTO players (name, slug) VALUES (?, ?)",
            [
                # Suffix slugs force the surname+initials path (the full
                # slug name never equals the board spelling verbatim).
                ("Kral A.", "adam-kral-1990"),
                ("Panasenko V.", "panasenko-v"),
                ("Bayer A.", "ales-bayer"),
                ("Novak P.", "petr-novak-1985"),
                ("Novak P.", "petr-novak-1990"),
            ],
        )
        self.resolver = moviodds_fixtures.NameResolver.from_db(self.conn)
        self.addCleanup(self.conn.close)

    def test_surname_initials_match(self) -> None:
        self.assertEqual(self.resolver.slug_for("Adam Kral"), "adam-kral-1990")
        self.assertEqual(self.resolver.slug_for("Volodymyr Panasenko"), "panasenko-v")
        self.assertEqual(self.resolver.stats["initials"], 2)

    def test_full_slug_name_and_reversed_order(self) -> None:
        self.assertEqual(self.resolver.slug_for("Ales Bayer"), "ales-bayer")
        self.assertEqual(self.resolver.slug_for("Bayer Ales"), "ales-bayer")
        self.assertEqual(self.resolver.stats["full"], 2)

    def test_accents_are_folded(self) -> None:
        self.assertEqual(self.resolver.slug_for("Aleš Bayer"), "ales-bayer")

    def test_ambiguous_surname_is_never_guessed(self) -> None:
        # Both players display as "Novak P." and their slugs carry birth years,
        # so only the surname+initials key matches — and it matches twice.
        self.assertEqual(self.resolver.slug_for("Petr Novak"), "")
        self.assertEqual(self.resolver.stats["ambiguous"], 1)

    def test_unmatched_names(self) -> None:
        self.assertEqual(self.resolver.slug_for("Zzz Zzy"), "")
        self.assertEqual(self.resolver.slug_for("  "), "")
        self.assertEqual(self.resolver.stats["unmatched"], 2)


class LoadApiKeyTests(unittest.TestCase):
    def test_environment_takes_precedence(self) -> None:
        with patch.dict(os.environ, {"MOVIODDS_API_KEY": "env-key"}, clear=False):
            self.assertEqual(moviodds_fixtures.load_api_key(env_file="missing.env"), "env-key")

    def test_env_file_fallback(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with tempfile.TemporaryDirectory() as tmp:
                env_path = Path(tmp) / ".env"
                env_path.write_text(
                    "# comment\nODDS_SYNC_PROVIDER=moviodds\nMOVIODDS_API_KEY='file-key'\n",
                    encoding="utf-8",
                )
                self.assertEqual(moviodds_fixtures.load_api_key(env_path), "file-key")

    def test_missing_everywhere(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(moviodds_fixtures.load_api_key(env_file="missing.env"), "")


if __name__ == "__main__":
    unittest.main()