from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import moviodds_results, settle_predictions
from scripts.tt_processor import flatten_moviodds_result, flatten_moviodds_sets

NOW = datetime(2026, 12, 15, 20, 0, 0, tzinfo=timezone.utc)


def result_row(
    fixture_id: str = "206251430",
    league: str = "Setka Cup",
    status: str = "finished",
    finished_at: str = "2026-12-14T23:47:50Z",
    home: str = "Milan Smrcek",
    away: str = "Vaclav Dolezal",
    final_score: str = "11-4,9-11,11-6,11-4",
    periods: list[dict] | None = None,
) -> dict:
    if periods is None:
        periods = [
            {"name": f"Set {index}", "score": part}
            for index, part in enumerate(final_score.split(","), start=1)
        ]
    return {
        "fixture_id": fixture_id,
        "home": home,
        "away": away,
        "league": league,
        "final_score": final_score,
        "periods": periods,
        "status": status,
        "finished_at": finished_at,
    }


class GroupResultsTests(unittest.TestCase):
    def group(self, rows: list[dict], days: int = 7) -> tuple[dict, dict]:
        return moviodds_results.group_results(rows, NOW, days, lambda name: f"slug-{name.split()[-1].lower()}")

    def test_finished_supported_league_result_is_grouped_by_date(self) -> None:
        by_date, stats = self.group([result_row()])
        self.assertEqual(list(by_date), ["2026-12-14"])
        row = by_date["2026-12-14"][0]
        self.assertEqual(row["fixture_id"], "206251430")
        self.assertEqual(row["home_slug"], "slug-smrcek")
        self.assertEqual(row["away_slug"], "slug-dolezal")
        self.assertEqual(stats["kept"], 1)

    def test_unsupported_league_unfinished_and_out_of_window_are_skipped(self) -> None:
        rows = [
            result_row("1", league="WTT Finals Hong Kong"),  # not a MoviOdds fixture league
            result_row("2", status="live"),  # not finished
            result_row("3", finished_at="2026-10-01T10:00:00Z"),  # outside the window
            result_row("4", finished_at="not-a-date"),  # unparseable timestamp
            result_row("5", home="", away="Someone"),  # missing participant
        ]
        by_date, stats = self.group(rows)
        self.assertEqual(by_date, {})
        self.assertEqual(stats["league"], 1)
        self.assertEqual(stats["status"], 2)
        self.assertEqual(stats["window"], 2)

    def test_rows_spanning_midnight_keep_their_finished_date(self) -> None:
        by_date, _ = self.group([result_row(finished_at="2026-12-15T00:30:00Z")])
        self.assertEqual(list(by_date), ["2026-12-15"])


class ProcessorFlattenTests(unittest.TestCase):
    def test_sets_and_winner_come_from_period_scores(self) -> None:
        row = flatten_moviodds_result(result_row(), "2026-12-14")
        self.assertEqual(row["source"], "moviodds")
        self.assertEqual(row["date"], "2026-12-14")
        self.assertEqual(row["start_time_utc"], "")
        self.assertEqual(row["tournament_name"], "Setka Cup")
        self.assertEqual((row["home_sets_won"], row["away_sets_won"]), (3, 1))
        self.assertEqual(row["winner"], "home")
        self.assertEqual(row["home_set1"], 11)
        self.assertEqual(row["away_set2"], 11)
        self.assertEqual(row["home_set5"], "")

        sets = flatten_moviodds_sets(result_row())
        self.assertEqual(len(sets), 4)
        self.assertEqual(sets[1]["set_winner"], "away")  # 9-11
        self.assertEqual(sets[1]["set_number"], 2)

    def test_final_score_is_the_fallback_when_periods_are_absent(self) -> None:
        row = flatten_moviodds_result(
            result_row(final_score="11-4,11-7", periods=[]), "2026-12-14"
        )
        self.assertEqual((row["home_sets_won"], row["away_sets_won"]), (2, 0))
        self.assertEqual(row["winner"], "home")
        self.assertEqual(len(flatten_moviodds_sets(result_row(final_score="11-4,11-7", periods=[]))), 2)

    def test_unparseable_scores_yield_no_winner(self) -> None:
        row = flatten_moviodds_result(
            result_row(final_score="retired", periods=[]), "2026-12-14"
        )
        self.assertEqual(row["winner"], "")
        self.assertEqual(row["home_sets_won"], "")
        self.assertEqual(row["status_description"], "finished")


class SettlementFallbackTests(unittest.TestCase):
    def build_index_db(self, rows: list[tuple]) -> Path:
        conn = sqlite3.connect(":memory:")
        conn.execute(
            "CREATE TABLE matches (date TEXT, home_name TEXT, away_name TEXT, winner TEXT, "
            "source TEXT, status_description TEXT)"
        )
        conn.executemany(
            "INSERT INTO matches VALUES (?, ?, ?, ?, 'moviodds', 'finished')",
            [(day, home, away, winner) for day, home, away, winner in rows],
        )
        conn.commit()
        path = Path(tempfile.mkdtemp()) / "tt.db"
        file_conn = sqlite3.connect(path)
        conn.backup(file_conn)
        file_conn.close()
        conn.close()
        return path

    def test_unique_candidate_settles(self) -> None:
        path = self.build_index_db([("2026-12-14", "Milan Smrcek", "Vaclav Dolezal", "away")])
        with patch.object(settle_predictions, "HISTORY_DB", path):
            index = settle_predictions.moviodds_results_by_name("2026-12-01")
        matched = settle_predictions._name_date_match(
            index,
            {"home": "Vaclav Dolezal", "away": "Milan Smrcek"},  # reversed orientation is fine
            "2026-12-14T22:30:00+00:00",
        )
        self.assertEqual(matched, ("Milan Smrcek", "Vaclav Dolezal", 0))

    def test_midnight_finish_is_found_through_the_next_day(self) -> None:
        path = self.build_index_db([("2026-12-15", "A One", "B Two", "home")])
        with patch.object(settle_predictions, "HISTORY_DB", path):
            index = settle_predictions.moviodds_results_by_name("2026-12-01")
        matched = settle_predictions._name_date_match(
            index, {"home": "A One", "away": "B Two"}, "2026-12-14T23:40:00+00:00"
        )
        self.assertIsNotNone(matched)

    def test_ambiguous_pair_never_settles(self) -> None:
        # Same pair twice within the window: no way to prove which match the
        # forecast referred to, so settlement must abstain.
        path = self.build_index_db(
            [
                ("2026-12-14", "A One", "B Two", "home"),
                ("2026-12-15", "A One", "B Two", "away"),
            ]
        )
        with patch.object(settle_predictions, "HISTORY_DB", path):
            index = settle_predictions.moviodds_results_by_name("2026-12-01")
        self.assertIsNone(
            settle_predictions._name_date_match(
                index, {"home": "A One", "away": "B Two"}, "2026-12-14T12:00:00+00:00"
            )
        )

    def test_missing_names_abstain(self) -> None:
        path = self.build_index_db([("2026-12-14", "A One", "B Two", "home")])
        with patch.object(settle_predictions, "HISTORY_DB", path):
            index = settle_predictions.moviodds_results_by_name("2026-12-01")
        self.assertIsNone(
            settle_predictions._name_date_match(index, {"home": "", "away": "B Two"}, "2026-12-14T12:00:00+00:00")
        )


if __name__ == "__main__":
    unittest.main()