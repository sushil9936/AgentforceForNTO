import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import run_eval  # noqa: E402


class TestJudgePrompt(unittest.TestCase):
    def test_multiturn_prompt_shows_every_agent_reply(self):
        # The judge used to see both user turns but only the final reply, and
        # flagged turn 1 as "unanswered" although the agent had answered it.
        p = run_eval.build_judge_prompt(
            ["Where is order 1001?", "How do I return it?"],
            ["Order 1001 shipped.", "Returns are accepted within 30 days."],
            "KB",
        )
        self.assertIn("Turn 1 user: Where is order 1001?", p)
        self.assertIn("Turn 1 agent: Order 1001 shipped.", p)
        self.assertIn("Turn 2 user: How do I return it?", p)
        self.assertIn("Turn 2 agent: Returns are accepted within 30 days.", p)

    def test_prompt_says_omissions_are_not_unfaithful(self):
        p = run_eval.build_judge_prompt(["q"], ["a"], "KB")
        self.assertIn("Do NOT mark a response UNFAITHFUL for leaving something out", p)

    def test_single_turn_prompt_includes_question_reply_and_knowledge(self):
        p = run_eval.build_judge_prompt(["Return window?"], ["30 days."], "KNOWLEDGE-TEXT")
        self.assertIn("Turn 1 user: Return window?", p)
        self.assertIn("Turn 1 agent: 30 days.", p)
        self.assertIn("KNOWLEDGE-TEXT", p)


if __name__ == "__main__":
    unittest.main()
