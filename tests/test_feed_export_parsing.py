import unittest

from scripts.export_best_bets import _parse_edge, _parse_win_pct


class ExportParsingTests(unittest.TestCase):
    def test_win_probability_formats(self):
        self.assertEqual(_parse_win_pct("65%"), 0.65)
        self.assertEqual(_parse_win_pct(65), 0.65)
        self.assertEqual(_parse_win_pct(0.65), 0.65)

    def test_missing_or_invalid_probability_is_unavailable(self):
        for value in (None, "", "—", "unknown", float("nan"), 101, -1):
            with self.subTest(value=value):
                self.assertIsNone(_parse_win_pct(value))

    def test_edge_percent_is_parsed_and_invalid_data_is_unavailable(self):
        self.assertEqual(_parse_edge("4%"), 0.04)
        self.assertEqual(_parse_edge(-0.04), -0.04)
        self.assertIsNone(_parse_edge("unknown"))
        self.assertIsNone(_parse_edge(float("inf")))


if __name__ == "__main__":
    unittest.main()
