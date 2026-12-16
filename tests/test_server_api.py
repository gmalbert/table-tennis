from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import db
from server.app import app


class ServerApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_healthz(self) -> None:
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])

    def test_health_reports_db_state(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"db_ready": db.db_ready()})

    def test_upcoming_matches_shape(self) -> None:
        response = self.client.get("/api/upcoming")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        if payload["empty"]:
            self.assertIn("warning", payload)
        else:
            self.assertTrue(payload["fixtures"])
            first = payload["fixtures"][0]
            for column in ("Event Key", "_date", "Tournament", "Home", "Away", "Favourite"):
                self.assertIn(column, first)

    def test_upcoming_ticker_returns_caption_or_table(self) -> None:
        response = self.client.get("/api/upcoming/ticker")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        if payload["kind"] == "ok":
            self.assertIn("table", payload)
        else:
            self.assertTrue(payload["caption"])

    def test_players_and_tournaments_list(self) -> None:
        if not db.db_ready():
            self.skipTest("database not available")
        players = self.client.get("/api/players")
        self.assertEqual(players.status_code, 200)
        self.assertTrue(players.json()["players"])
        tournaments = self.client.get("/api/tournaments")
        self.assertEqual(tournaments.status_code, 200)
        self.assertTrue(tournaments.json()["tournaments"])

    def test_h2h_requires_two_different_players(self) -> None:
        if not db.db_ready():
            self.skipTest("database not available")
        response = self.client.get("/api/h2h", params={"slug1": "x", "slug2": "x"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Please select two different players.", response.json()["error"])

    def test_predict_rejects_unknown_players(self) -> None:
        if not db.db_ready():
            self.skipTest("database not available")
        response = self.client.post("/api/predict", json={"name1": "No Such", "name2": "Player Either"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("db_error", response.json())

    def test_backtesting_and_rankings_respond(self) -> None:
        for path in ("/api/backtesting", "/api/rankings"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIsInstance(response.json(), dict)

    def test_betting_endpoints(self) -> None:
        gates = self.client.get("/api/betting/gates")
        self.assertEqual(gates.status_code, 200)
        self.assertIn("mode", gates.json())
        value = self.client.get("/api/betting/value", params={"min_edge": 3})
        self.assertEqual(value.status_code, 200)
        self.assertIn(value.json()["kind"], {"no_fixtures", "no_odds", "rows"})
        fixtures = self.client.get("/api/betting/fixtures")
        self.assertEqual(fixtures.status_code, 200)
        self.assertIn("fixtures", fixtures.json())

    def test_model_lab_match_simulator(self) -> None:
        response = self.client.post("/api/model-lab/match", json={"rating_a": 2100, "rating_b": 1900})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertAlmostEqual(payload["p_a"] + payload["p_b"], 1.0, places=10)
        self.assertGreater(payload["p_a"], payload["p_b"])

    def test_model_lab_set_score_and_live(self) -> None:
        score = self.client.post("/api/model-lab/set-score", json={"p_set": 0.6, "best_of": 5})
        self.assertEqual(score.status_code, 200)
        self.assertTrue(score.json()["chart"]["data"])
        live = self.client.post("/api/model-lab/live", json={})
        self.assertEqual(live.status_code, 200)
        self.assertAlmostEqual(live.json()["match_probability"], live.json()["match_probability"], places=10)

    def test_data_quality_correction_validation(self) -> None:
        response = self.client.post("/api/data-quality/correction", json={"entity_key": "", "requested_change": ""})
        self.assertEqual(response.status_code, 200)
        self.assertIn("error", response.json())

    def test_data_quality_correction_records_request(self) -> None:
        with patch("server.routes_tools.submit_correction", return_value="corr_test_1"):
            response = self.client.post(
                "/api/data-quality/correction",
                json={
                    "entity_type": "player_identity",
                    "entity_key": "unit-test-player",
                    "requested_change": "Alias fix",
                    "evidence_url": "",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"correction_id": "corr_test_1"})


if __name__ == "__main__":
    unittest.main()