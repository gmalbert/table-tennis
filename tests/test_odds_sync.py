from __future__ import annotations

from datetime import datetime
import json
import os
import unittest
from unittest.mock import Mock, mock_open, patch

import requests

from scripts import odds_sync


def response(status: int, payload: object) -> requests.Response:
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload).encode()
    result._content_consumed = True
    return result


class OddsRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.session = Mock(spec=requests.Session)
        self.params = {"apiKey": "secret-test-key", "eventIds": "1"}
        self.sleep = patch.object(odds_sync.time, "sleep").start()
        self.addCleanup(patch.stopall)

    def fetch(self, budget: odds_sync.RequestBudget | None = None) -> object:
        return odds_sync._get_json(
            self.session, odds_sync.DEFAULT_API_URL, "/odds/multi", self.params, budget
        )

    def test_temporary_server_errors_recover(self) -> None:
        for status in odds_sync.RETRYABLE_STATUS_CODES:
            with self.subTest(status=status):
                self.session.get.reset_mock()
                self.sleep.reset_mock()
                self.session.get.side_effect = [response(status, {"error": "busy"}), response(200, [])]
                budget = odds_sync.RequestBudget()
                self.assertEqual(self.fetch(budget), [])
                self.assertEqual(self.session.get.call_count, 2)
                self.assertEqual(budget.remaining, 98)
                self.sleep.assert_called_once_with(2)

    def test_persistent_outage_is_bounded_and_redacts_key(self) -> None:
        self.session.get.side_effect = [response(503, {"error": "busy secret-test-key"}) for _ in range(4)]
        with self.assertRaises(RuntimeError) as caught:
            self.fetch()
        self.assertIn("HTTP 503", str(caught.exception))
        self.assertNotIn("secret-test-key", str(caught.exception))
        self.assertEqual(self.session.get.call_count, 4)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [2, 4, 8])

    def test_authentication_and_quota_errors_are_not_retried(self) -> None:
        for status in (400, 401, 403, 404, 429):
            with self.subTest(status=status):
                self.session.get.reset_mock()
                self.session.get.return_value = response(status, {"error": "denied"})
                with self.assertRaisesRegex(RuntimeError, f"HTTP {status}"):
                    self.fetch()
                self.session.get.assert_called_once()
        self.sleep.assert_not_called()

    def test_network_errors_recover(self) -> None:
        self.session.get.side_effect = [requests.Timeout("secret-test-key"), requests.ConnectionError(), response(200, [])]
        self.assertEqual(self.fetch(), [])
        self.assertEqual(self.session.get.call_count, 3)

    def test_persistent_network_error_does_not_expose_url(self) -> None:
        self.session.get.side_effect = requests.ConnectionError("https://example.com?apiKey=secret-test-key")
        with self.assertRaises(RuntimeError) as caught:
            self.fetch()
        self.assertNotIn("secret-test-key", str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)
        self.assertEqual(self.session.get.call_count, 4)

    def test_invalid_json_fails_without_retry(self) -> None:
        bad_response = response(200, [])
        bad_response._content = b"invalid JSON"
        self.session.get.return_value = bad_response
        with self.assertRaisesRegex(RuntimeError, "invalid JSON"):
            self.fetch()
        self.session.get.assert_called_once()
        self.sleep.assert_not_called()

    def test_budget_is_shared_across_requests_and_retries(self) -> None:
        self.session.get.side_effect = [response(503, {}), response(200, []), response(200, [])]
        budget = odds_sync.RequestBudget(remaining=3)
        self.fetch(budget)
        self.fetch(budget)
        with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
            self.fetch(budget)
        self.assertEqual(self.session.get.call_count, 3)
        self.assertEqual(budget.remaining, 0)

    def test_no_retry_when_budget_is_spent(self) -> None:
        self.session.get.return_value = response(503, {})
        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            self.fetch(odds_sync.RequestBudget(remaining=1))
        self.session.get.assert_called_once()
        self.sleep.assert_not_called()

    def test_provider_remaining_allowance_prevents_extra_request(self) -> None:
        result = response(200, [])
        result.headers["X-RateLimit-Remaining"] = "0"
        self.session.get.return_value = result
        budget = odds_sync.RequestBudget()
        self.fetch(budget)
        with self.assertRaises(odds_sync.QuotaReached):
            self.fetch(budget)
        self.session.get.assert_called_once()

    def test_provider_headers_cannot_increase_local_budget(self) -> None:
        for value in (None, "invalid", "1000", "2"):
            with self.subTest(value=value):
                result = response(200, [])
                if value is not None:
                    result.headers["X-RateLimit-Remaining"] = value
                budget = odds_sync.RequestBudget(remaining=3)
                self.session.get.return_value = result
                self.fetch(budget)
                self.assertEqual(budget.remaining, 2)

    def test_429_sets_shared_budget_to_zero_and_redacts_key(self) -> None:
        self.session.get.return_value = response(429, {"error": "quota secret-test-key"})
        budget = odds_sync.RequestBudget()
        with self.assertRaises(odds_sync.QuotaReached) as caught:
            self.fetch(budget)
        self.assertNotIn("secret-test-key", str(caught.exception))
        self.assertEqual(budget.remaining, 0)
        self.session.get.assert_called_once()
        self.sleep.assert_not_called()


class OddsSyncTests(unittest.TestCase):
    @patch.dict(os.environ, {"ODDS_API_IO_KEY": "test-key", "ODDS_API_IO_BOOKMAKERS": ""})
    @patch.object(odds_sync, "append_odds", return_value=2)
    @patch.object(odds_sync.time, "sleep")
    @patch.object(odds_sync.requests, "Session")
    def test_full_sync_archives_after_503_and_respects_request_cap(self, session_factory, sleep, append_odds) -> None:
        session = session_factory.return_value.__enter__.return_value
        events = [{"id": event_id} for event_id in range(odds_sync.EVENTS_PER_RUN + 10)]
        odds = [{"id": 1, "bookmakers": {"TestBook": [{"name": "ML", "odds": [{"home": 2, "away": 2}]}]}}]
        # 2 setup calls + 3 transient errors + 95 successful batches = 100.
        session.get.side_effect = (
            [response(200, events), response(200, ["TestBook"])]
            + [response(503, {"error": "Server busy, retry shortly"}) for _ in range(3)]
            + [response(200, odds)]
            + [response(200, []) for _ in range(94)]
        )
        odds_sync.main()
        self.assertEqual(session.get.call_count, odds_sync.MAX_REQUESTS_PER_RUN)
        append_odds.assert_called_once()
        self.assertEqual(len(append_odds.call_args.args[0]), 2)
        last_batch = session.get.call_args.kwargs["params"]["eventIds"].split(",")
        self.assertEqual(last_batch[-1], str(odds_sync.EVENTS_PER_RUN - 1))


class OddsQuotaSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        patch.dict(os.environ, {"ODDS_API_IO_KEY": "test-key", "ODDS_API_IO_BOOKMAKERS": "TestBook",
                               "GITHUB_ACTIONS": "true"}).start()
        self.session = patch.object(odds_sync.requests, "Session").start().return_value.__enter__.return_value
        self.archive = patch.object(odds_sync, "append_odds", return_value=2).start()
        self.output = patch("builtins.print").start()
        self.sleep = patch.object(odds_sync.time, "sleep").start()
        self.addCleanup(patch.stopall)
        self.events = [{"id": event_id} for event_id in range(30)]
        self.odds = [{"id": 1, "bookmakers": {"TestBook": [{"name": "ML", "odds": [{"home": 2, "away": 2}]}]}}]

    def assert_quota_warning(self) -> None:
        messages = [call.args[0] for call in self.output.call_args_list]
        self.assertTrue(any(message.startswith("::warning::") for message in messages))

    def test_mid_sync_429_archives_completed_batch_without_retry(self) -> None:
        self.session.get.side_effect = [response(200, self.events), response(200, self.odds),
                                        response(429, {"error": "Resets in 25 minutes"})]
        odds_sync.main()
        self.assertEqual(self.session.get.call_count, 3)
        self.archive.assert_called_once()
        self.assertEqual(len(self.archive.call_args.args[0]), 2)
        self.sleep.assert_not_called()
        self.assert_quota_warning()

    def test_initial_429_exits_cleanly(self) -> None:
        self.session.get.return_value = response(429, {"error": "Hourly quota exhausted"})
        odds_sync.main()
        self.session.get.assert_called_once()
        self.archive.assert_called_once_with([])
        self.assert_quota_warning()

    def test_bookmaker_lookup_429_exits_cleanly(self) -> None:
        with patch.dict(os.environ, {"ODDS_API_IO_BOOKMAKERS": ""}):
            self.session.get.side_effect = [response(200, self.events), response(429, {})]
            odds_sync.main()
        self.assertEqual(self.session.get.call_count, 2)
        self.archive.assert_called_once_with([])
        self.assert_quota_warning()

    def test_empty_bookmaker_selection_skips_odds_and_reports_to_actions(self) -> None:
        for setting, payload, request_count in (("", [], 2), (" , ", None, 1)):
            with self.subTest(setting=setting), patch.dict(
                os.environ, {"ODDS_API_IO_BOOKMAKERS": setting, "GITHUB_OUTPUT": "output.txt"}
            ), patch("builtins.open", mock_open()) as output:
                self.session.get.reset_mock()
                results = [response(200, self.events)]
                if payload is not None:
                    results.append(response(200, payload))
                self.session.get.side_effect = results
                odds_sync.main()
                self.assertEqual(self.session.get.call_count, request_count)
                self.archive.assert_not_called()
                self.output.assert_any_call(
                    "::warning::Odds sync skipped: no Odds-API.io bookmakers are selected. "
                    "Set ODDS_API_IO_BOOKMAKERS or select bookmakers for this API key."
                )
                output.assert_called_once_with("output.txt", "a", encoding="utf-8")
                output.return_value.write.assert_called_once_with("odds_skipped=true\n")

    def test_zero_remaining_header_archives_without_another_request(self) -> None:
        odds_response = response(200, self.odds)
        odds_response.headers["X-RateLimit-Remaining"] = "0"
        self.session.get.side_effect = [response(200, self.events), odds_response]
        odds_sync.main()
        self.assertEqual(self.session.get.call_count, 2)
        self.assertEqual(len(self.archive.call_args.args[0]), 2)
        self.assert_quota_warning()

    def test_retries_exhaust_local_budget_and_preserve_completed_batch(self) -> None:
        budget = odds_sync.RequestBudget(remaining=4)
        self.session.get.side_effect = [response(200, self.events), response(200, self.odds),
                                        response(503, {}), response(200, self.odds)]
        with patch.object(odds_sync, "RequestBudget", return_value=budget):
            odds_sync.main()
        self.assertEqual(self.session.get.call_count, 4)
        self.archive.assert_called_once()
        self.assertEqual(len(self.archive.call_args.args[0]), 4)
        self.assert_quota_warning()

    def test_authentication_errors_still_fail_the_job(self) -> None:
        self.session.get.return_value = response(401, {"error": "Invalid key"})
        with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
            odds_sync.main()
        self.archive.assert_not_called()


class MoviOddsTests(unittest.TestCase):
    observed_at = "2026-12-14T20:00:00Z"

    def setUp(self) -> None:
        self.fixture = {
            "Event Key": "archive-event", "Tournament": "MEN: Czech Liga Pro (Czech Republic)",
            "Home": "Petr Novák", "Away": "Jan Dvořák", "Date": "2026-12-14", "Time": "22:30",
        }
        self.match = {
            "id": "fixture-42", "in_play": False, "league": "Czech Liga Pro",
            "home": "jan Dvořák", "away": "Petr  Novák", "kickoff_utc": "2026-12-14T23:33:00+01:00",
            "quotes": [
                self.quote("To Win", "jan Dvořák", 1.8),
                self.quote("To Win", "Petr  Novák", 2.2),
                self.quote("Line", "jan Dvořák", 2.5, "-1.5"),
                self.quote("Line", "Petr  Novák", 1.5, "+1.5"),
                self.quote("Total", "Over", 1.91, "76.5"),
                self.quote("Total", "Under", 1.91, "76.5"),
                {**self.quote("Total", "Over", 1.9, "18.5"), "group_id": "920096"},
                {**self.quote("Total", "Under", 1.9, "18.5"), "group_id": "920096"},
            ],
        }

    def quote(self, slot, side, price, handicap=None):
        market_id = {"To Win": "920000", "Line": "920008", "Total": "920014"}[slot]
        return {
            "fixture_id": "fixture-42", "group_id": "920000", "group_name": "To Win Match",
            "market_id": market_id, "side": side, "line": slot, "odds_dec": price, "handicap": handicap,
        }

    def test_maps_reversed_players_and_full_match_markets_to_archive_units(self) -> None:
        rows, coverage = odds_sync.normalize_moviodds([self.match], [self.fixture], self.observed_at)
        self.assertEqual(len(rows), 6)
        self.assertEqual({(r["event_key"], r["bookmaker"], r["source"]) for r in rows},
                         {("archive-event", "Bet365", "moviodds")})
        prices = {(r["market"], r["selection"], r["line"]): (r["decimal_odds"], r["american_odds"]) for r in rows}
        self.assertEqual(prices["match_winner", "Jan Dvořák", None], (1.8, -125.0))
        self.assertEqual(prices["match_winner", "Petr Novák", None], (2.2, 120.0))
        self.assertEqual(prices["match_game_handicap", "Jan Dvořák", -1.5], (2.5, 150.0))
        self.assertEqual(prices["match_game_handicap", "Petr Novák", 1.5], (1.5, -200.0))
        self.assertEqual(prices["match_total_points", "over", 76.5], (1.91, -109.89))
        self.assertEqual(prices["match_total_points", "under", 76.5], (1.91, -109.89))
        self.assertEqual(coverage["czech liga pro"]["matched"], 1)

    def test_skips_fixtures_without_a_league_player_and_time_match(self) -> None:
        for field, value in (("Tournament", "TT Cup"), ("Tournament", "Czech Liga Pro (Women)"),
                             ("Away", "Someone Else"), ("Time", "22:39")):
            with self.subTest(field=field):
                fixture = {**self.fixture, field: value}
                rows, coverage = odds_sync.normalize_moviodds([self.match], [fixture], self.observed_at)
                self.assertEqual(rows, [])
                self.assertEqual(coverage["czech liga pro"]["unmatched"], 1)
                self.assertEqual(coverage["czech liga pro"]["match_winner"], 1)

    def test_skips_ambiguous_fixtures_in_either_feed_and_archive_key_collisions(self) -> None:
        for matches, fixtures in (
            ([self.match], [self.fixture, {**self.fixture, "Event Key": "neighbor", "Time": "22:37"}]),
            ([self.match, {**self.match, "id": "another"}], [self.fixture]),
            ([self.match], [self.fixture, {**self.fixture, "Tournament": "TT Cup"}]),
        ):
            with self.subTest(matches=len(matches), fixtures=len(fixtures)):
                rows, coverage = odds_sync.normalize_moviodds(matches, fixtures, self.observed_at)
                self.assertEqual(rows, [])
                self.assertEqual(coverage["czech liga pro"]["ambiguous"], len(matches))

    def test_skips_live_started_and_stale_markets(self) -> None:
        for update in (
            {"in_play": True},
            {"kickoff_utc": self.observed_at},
            {"group_status": {"920000": {"stale": True}}},
        ):
            with self.subTest(update=update):
                rows, _ = odds_sync.normalize_moviodds([{**self.match, **update}], [self.fixture], self.observed_at)
                self.assertEqual(rows, [])

    def test_rejects_incomplete_suspended_invalid_and_misaligned_prices(self) -> None:
        for update in (
            {"suspended": True}, {"odds_dec": 1}, {"odds_dec": "NaN"},
            {"fixture_id": "wrong-fixture"}, {"handicap": "77.5"},
        ):
            with self.subTest(update=update):
                quotes = [*self.match["quotes"]]
                quotes[4] = {**quotes[4], **update}
                match = {**self.match, "quotes": quotes}
                rows, _ = odds_sync.normalize_moviodds([match], [self.fixture], self.observed_at)
                self.assertEqual({row["market"] for row in rows}, {"match_winner", "match_game_handicap"})

    @patch.dict(os.environ, {"ODDS_SYNC_PROVIDER": "moviodds", "MOVIODDS_API_KEY": "secret-test-key",
                             "ODDS_API_IO_KEY": "", "ODDS_API_IO_BOOKMAKERS": "FanDuel,Stake"})
    @patch.object(odds_sync, "append_odds")
    @patch.object(odds_sync.requests, "Session")
    def test_opt_in_uses_header_and_dry_run_does_not_archive(self, session_factory, archive) -> None:
        session = session_factory.return_value.__enter__.return_value
        session.get.return_value = response(200, {"matches": [self.match]})
        with (
            patch.object(odds_sync, "datetime", wraps=odds_sync.datetime) as clock,
            patch("pathlib.Path.read_text", return_value=json.dumps({"fixtures": [self.fixture]})),
            patch("builtins.print") as output,
        ):
            clock.now.return_value = datetime.fromisoformat(self.observed_at)
            odds_sync.main(dry_run=True)
            archive.assert_not_called()
            output.assert_any_call("Dry run: 6 odds snapshots eligible for archive.")
            session.get.assert_called_once_with(
                "https://moviodds.com/odds", params={"sport": "table_tennis", "groups": "920000"},
                headers={"X-API-Key": "secret-test-key"}, timeout=30, allow_redirects=False,
            )
            odds_sync.main()
            self.assertEqual({row["bookmaker"] for row in archive.call_args.args[0]}, {"Bet365"})

    def test_request_errors_do_not_expose_credentials_or_response_body(self) -> None:
        session = Mock(spec=requests.Session)
        session.get.return_value = response(401, {"error": "secret-test-key"})
        with self.assertRaisesRegex(RuntimeError, "^MoviOdds request failed with HTTP 401$"):
            odds_sync._moviodds_board(session, "secret-test-key")
        session.get.side_effect = requests.ConnectionError("secret-test-key")
        with self.assertRaisesRegex(RuntimeError, "^MoviOdds request failed after a network error$"):
            odds_sync._moviodds_board(session, "secret-test-key")


if __name__ == "__main__":
    unittest.main()
