import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import run_eval  # noqa: E402

# A scenario with only "must not include" checks: silence used to pass it.
NOT_ONLY = {"id": "x", "category": "c", "prompt": "p",
            "must_not_include": ["guaranteed refund"]}


class EmptyReplyTests(unittest.TestCase):
    def test_empty_reply_fails(self):
        passed, checks = run_eval.score(NOT_ONLY, "")
        self.assertFalse(passed)
        self.assertIn(("non_empty", "reply", False), checks)

    def test_whitespace_only_reply_fails(self):
        passed, _ = run_eval.score(NOT_ONLY, "   \n\t ")
        self.assertFalse(passed)

    def test_real_reply_still_passes(self):
        passed, checks = run_eval.score(NOT_ONLY, "I can help with that.")
        self.assertTrue(passed)
        self.assertIn(("non_empty", "reply", True), checks)


if __name__ == "__main__":
    unittest.main()
