"""Regression tests for the final-review findings on the stage-a-baseline branch."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard  # noqa: E402
import run_eval  # noqa: E402


def _res(sid, verdict, attempt):
    return {"id": sid, "category": "faithfulness-negative", "prompt": "p",
            "attempt": attempt, "response": "resp", "error": None, "passed": True,
            "checks": [], "latency_s": 1.0, "judge": [verdict, "why"]}


class TestDashboardJudgeAcrossAttempts(unittest.TestCase):
    def test_unfaithful_earlier_attempt_is_not_hidden_by_last(self):
        latest = [_res("pm", "UNFAITHFUL", 1), _res("pm", "FAITHFUL", 2),
                  _res("pm", "FAITHFUL", 3)]
        row = dashboard.scenario_rows(latest)
        self.assertIn("FAITHFUL 2/3", row)
        self.assertIn('badge bad">FAITHFUL 2/3', row)

    def test_all_faithful_attempts_show_ok_with_count(self):
        latest = [_res("pm", "FAITHFUL", 1), _res("pm", "FAITHFUL", 2)]
        row = dashboard.scenario_rows(latest)
        self.assertIn('badge ok">FAITHFUL 2/2', row)


class TestFlakyKpiSingleAttempt(unittest.TestCase):
    def test_single_attempt_run_shows_flaky_not_measured(self):
        row = {"ts": "2026-12-26T10:00:00Z", "label": "one-shot", "judge": False,
               "total": 25, "accuracy_pass": 25, "accuracy_rate": 100.0,
               "deflection_rate": 96.0, "judged": 0, "faithful_pass": 0,
               "faithful_rate": None, "avg_latency_s": 3.5, "max_latency_s": 6.0,
               "repeat": 1, "flaky_count": 0}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "history.jsonl"), "w") as f:
                f.write(json.dumps(row) + "\n")
            with open(os.path.join(d, "results.json"), "w") as f:
                json.dump([], f)
            with mock.patch.object(dashboard, "HERE", d):
                dashboard.build()
            out = open(os.path.join(d, "dashboard.html")).read()
        self.assertNotIn("over 1 attempts each", out)
        self.assertIn("run with --repeat N", out)


class TestEndSessionNeverCrashesRun(unittest.TestCase):
    def test_timeout_on_delete_is_swallowed(self):
        def slow(*a, **k):
            raise subprocess.TimeoutExpired(cmd="curl", timeout=10)
        with mock.patch.object(run_eval, "_curl", slow):
            run_eval.end_session("tok", "sid")  # must not raise


class TestJudgeFailsFast(unittest.TestCase):
    def test_misconfigured_judge_exits_before_running(self):
        with mock.patch.object(run_eval, "_make_judge_client",
                               return_value=(None, "no judge key")):
            with self.assertRaises(SystemExit) as cm:
                run_eval.prepare_judge(True)
        self.assertIn("no judge key", str(cm.exception.code))

    def test_judge_off_needs_no_client(self):
        with mock.patch.object(run_eval, "_make_judge_client",
                               side_effect=AssertionError("should not be called")):
            self.assertIsNone(run_eval.prepare_judge(False))

    def test_judge_reuses_prepared_client(self):
        reply = SimpleNamespace(content=[SimpleNamespace(
            type="text", text='{"verdict": "FAITHFUL", "reasoning": "ok"}')])
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: reply))
        with mock.patch.object(run_eval, "_make_judge_client",
                               side_effect=AssertionError("built per attempt")):
            verdict = run_eval.judge_faithfulness(["q"], ["a"], (client, "m"))
        self.assertEqual(verdict, ("FAITHFUL", "ok"))


if __name__ == "__main__":
    unittest.main()
