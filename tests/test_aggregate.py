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


if __name__ == "__main__":
    unittest.main()
