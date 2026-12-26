import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard  # noqa: E402

OLD_ROW = {"ts": "2026-08-04T22:34:15Z", "label": "old-run", "judge": True, "total": 18,
           "accuracy_pass": 18, "accuracy_rate": 100.0, "deflection_rate": 100.0,
           "judged": 18, "faithful_pass": 18, "faithful_rate": 100.0,
           "avg_latency_s": 3.8, "max_latency_s": 6.12}
NEW_ROW = {**OLD_ROW, "ts": "2026-12-11T10:00:00Z", "label": "new-run",
           "repeat": 5, "flaky_count": 2}


def _res(sid, passed, attempt):
    return {"id": sid, "category": "policy-rag", "prompt": "p", "attempt": attempt,
            "response": "resp", "error": None, "passed": passed, "checks": [],
            "latency_s": 1.0, "judge": None}


class TestDashboard(unittest.TestCase):
    def test_old_and_new_history_rows_render(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "history.jsonl"), "w") as f:
                f.write(json.dumps(OLD_ROW) + "\n" + json.dumps(NEW_ROW) + "\n")
            with open(os.path.join(d, "results.json"), "w") as f:
                json.dump([_res("a", True, 1)], f)
            dashboard.HERE = d
            dashboard.build()
            html_out = open(os.path.join(d, "dashboard.html")).read()
        self.assertIn("new-run", html_out)
        self.assertIn("Flaky", html_out)

    def test_old_row_only_shows_flaky_not_available(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "history.jsonl"), "w") as f:
                f.write(json.dumps(OLD_ROW) + "\n")
            dashboard.HERE = d
            dashboard.build()
            html_out = open(os.path.join(d, "dashboard.html")).read()
        self.assertIn("n/a", html_out)

    def test_repeated_ids_collapse_to_one_row(self):
        rows = dashboard.scenario_rows([_res("a", True, 1), _res("a", False, 2), _res("a", True, 3)])
        self.assertEqual(rows.count("<tr>"), 1)
        self.assertIn("2/3", rows)


if __name__ == "__main__":
    unittest.main()
