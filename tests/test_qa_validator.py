from __future__ import annotations

from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from qa_validator import (  # noqa: E402
    format_report,
    load_json,
    validate_batch,
    validate_candidate,
)


class TestFourLegQaValidator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = load_json(REPO_ROOT / "config" / "trip_config.example.json")
        cls.mock_dataset = load_json(REPO_ROOT / "data" / "mock_candidates.json")
        cls.candidates = cls.mock_dataset["candidates"]
        cls.by_id = {c["candidate_id"]: c for c in cls.candidates}

    def test_mock_dataset_classification(self) -> None:
        results = validate_batch(self.candidates, self.config)
        result_map = {r.candidate_id: r for r in results}

        pass_item = result_map["CAND-001-PASS"]
        self.assertEqual(pass_item.status, "PASS")
        self.assertEqual(pass_item.score, 100)
        self.assertEqual(pass_item.reason_codes, [])

        warn_budget = result_map["CAND-002-WARN-BUDGET"]
        self.assertEqual(warn_budget.status, "WARNING")
        self.assertIn("WARN_ABOVE_TARGET_BUDGET", warn_budget.reason_codes)
        self.assertGreater(warn_budget.score, 0)

        warn_stay = result_map["CAND-003-WARN-SHORT-STAY"]
        self.assertEqual(warn_stay.status, "WARNING")
        self.assertIn("WARN_SHORT_LONGHAUL_STAY", warn_stay.reason_codes)
        self.assertGreater(warn_stay.score, 0)

        fail_chain = result_map["CAND-004-FAIL-BROKEN-CHAIN"]
        self.assertEqual(fail_chain.status, "FAIL")
        self.assertEqual(fail_chain.score, 0)
        self.assertIn("ERR_BROKEN_LEG_CHAIN", fail_chain.reason_codes)

        fail_dirty = result_map["CAND-005-FAIL-DIRTY-PRICE"]
        self.assertEqual(fail_dirty.status, "FAIL")
        self.assertEqual(fail_dirty.score, 0)
        self.assertIn("ERR_INVALID_LEG_COUNT", fail_dirty.reason_codes)
        self.assertIn("ERR_INVALID_PRICE", fail_dirty.reason_codes)

    def test_zero_pass_fallback_in_report(self) -> None:
        only_warnings = [
            self.by_id["CAND-002-WARN-BUDGET"],
            self.by_id["CAND-003-WARN-SHORT-STAY"],
        ]
        results = validate_batch(only_warnings, self.config)
        report = format_report(results, self.config)
        self.assertIn("Zero-PASS Fallback", report)

    def test_tight_connection_triggers_warning(self) -> None:
        tight_candidate = {
            "candidate_id": "CAND-TIGHT-CONN",
            "total_price": 35000,
            "currency": "TWD",
            "legs": [
                {
                    "leg_order": 1,
                    "flight_number": "BR191",
                    "origin": "HND",
                    "destination": "TPE",
                    "departure_time": "2027-01-03T12:40:00+09:00",
                    "arrival_time": "2027-01-03T15:35:00+08:00",
                },
                {
                    "leg_order": 2,
                    "flight_number": "BR67",
                    "origin": "TPE",
                    "destination": "LHR",
                    "departure_time": "2027-01-03T17:15:00+08:00",
                    "arrival_time": "2027-01-04T03:50:00+00:00",
                },
                {
                    "leg_order": 3,
                    "flight_number": "BR68",
                    "origin": "LHR",
                    "destination": "TPE",
                    "departure_time": "2027-02-14T21:15:00+00:00",
                    "arrival_time": "2027-02-15T18:50:00+08:00",
                },
                {
                    "leg_order": 4,
                    "flight_number": "BR192",
                    "origin": "TPE",
                    "destination": "HND",
                    "departure_time": "2027-04-10T07:30:00+08:00",
                    "arrival_time": "2027-04-10T11:45:00+09:00",
                },
            ],
        }
        result = validate_candidate(tight_candidate, self.config)
        self.assertEqual(result.status, "WARNING")
        self.assertIn("WARN_TIGHT_CONNECTION", result.reason_codes)


if __name__ == "__main__":
    unittest.main()
