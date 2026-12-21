import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from models.frontier_model import canonical_event_key
from scripts import moviodds_fixtures
from scripts.export_best_bets import export

NOW = datetime(2026, 12, 21, 12, 30, tzinfo=timezone.utc)


def match():
    return {
        "id": "fixture-1", "league": "Setka Cup", "home": "Home Player",
        "away": "Away Player", "kickoff_utc": "2026-12-21T14:00:00Z", "in_play": False,
        "quotes": [
            {
                "fixture_id": "fixture-1", "group_id": "920000", "market_id": "920000",
                "side": side, "line": "To Win", "odds_dec": price,
            }
            for side, price in [("Home Player", 1.8), ("Away Player", 2.1)]
        ],
    }


class SameBoardTests(unittest.TestCase):
    def test_one_board_supplies_fixture_and_two_quotes_with_precompute_key(self):
        captured = []
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "players.db"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE players (name TEXT, slug TEXT)")
            with patch.object(moviodds_fixtures, "_moviodds_board", return_value=[match()]) as board:
                fixtures, _ = moviodds_fixtures.fetch_rows(
                    "test", db_path=db, now=NOW,
                    on_board=lambda raw, rows, observed: captured.extend(
                        moviodds_fixtures.quote_rows(raw, rows, observed)
                    ),
                )
            board.assert_called_once()
        row = fixtures[0]
        key = canonical_event_key(row["time"], row["home_player"], row["away_player"], row["tournament"])
        self.assertEqual(len(captured), 2)
        self.assertEqual({r["event_key"] for r in captured}, {key})
        self.assertEqual({r["observed_at"] for r in captured}, {NOW.isoformat()})

    def test_stale_board_quotes_are_not_archived(self):
        raw = match()
        raw["group_status"] = {"920000": {"stale": True}}
        fixtures = moviodds_fixtures.fixture_rows([raw], moviodds_fixtures.NameResolver([]), NOW)
        self.assertEqual(len(fixtures), 1)
        self.assertEqual(moviodds_fixtures.quote_rows([raw], fixtures, NOW), [])

    def test_missing_prices_and_paper_only_are_not_public_bets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "upcoming.json"
            row = {
                "_date": "2026-12-21", "Time": "14:00", "_conf_label": "High", "Abstain": False,
                "Win %": "70%", "Favourite": "Home", "Event Key": "one",
            }
            path.write_text(json.dumps({"fixtures": [row]}))
            out = export(path, NOW)
            self.assertEqual(out["meta"]["status"], "pipeline_pending")
            self.assertIn("no verified recent prices", out["meta"]["notes"])
            row.update({"_entry_price_observed_at": NOW.isoformat(), "_entry_bookmaker": "Bet365",
                        "_entry_decimal_odds": 1.62, "Model Edge": "8%"})
            path.write_text(json.dumps({"fixtures": [row]}))
            out = export(path, NOW)
            self.assertEqual(out["meta"]["status"], "release_hold")
            self.assertEqual(out["bets"], [])
            self.assertEqual(out["research_forecasts"][0]["reason"], "table_tennis_paper_only")
