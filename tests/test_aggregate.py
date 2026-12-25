import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import run_eval  # noqa: E402


def _r(sid, passed):
    return {"id": sid, "passed": passed}


class TestAggregate(unittest.TestCase):
    def test_rates_counts_attempts_per_id(self):
        results = [_r("a", True), _r("a", False), _r("a", True), _r("b", True)]
        self.assertEqual(run_eval.scenario_rates(results), {"a": (2, 3), "b": (1, 1)})

    def test_flaky_ids_excludes_all_pass_and_all_fail(self):
        results = (
            [_r("a", True), _r("a", True), _r("a", False)]
            + [_r("b", True)] * 3
            + [_r("c", False)] * 3
        )
        self.assertEqual(run_eval.flaky_ids(results), ["a"])

    def test_empty_results(self):
        self.assertEqual(run_eval.scenario_rates([]), {})
        self.assertEqual(run_eval.flaky_ids([]), [])


def _full(sid, passed, attempt):
    return {"id": sid, "category": "policy-rag", "passed": passed, "attempt": attempt,
            "response": "x", "error": None, "latency_s": 1.0, "judge": None}


class TestRepeat(unittest.TestCase):
    def test_compute_kpis_reports_flaky_count_and_repeat(self):
        results = [_full("a", True, 1), _full("a", False, 2), _full("a", True, 3),
                   _full("b", True, 1), _full("b", True, 2), _full("b", True, 3)]
        kpis = run_eval.compute_kpis(results, False)
        self.assertEqual(kpis["flaky_count"], 1)
        self.assertEqual(kpis["repeat"], 3)

    def test_repeat_must_be_positive(self):
        import argparse
        with self.assertRaises(argparse.ArgumentTypeError):
            run_eval.parse_repeat("0")
        with self.assertRaises(argparse.ArgumentTypeError):
            run_eval.parse_repeat("-2")
        self.assertEqual(run_eval.parse_repeat("5"), 5)


if __name__ == "__main__":
    unittest.main()
