import contextlib
import io
import os
import unittest
from unittest import mock

from tacman import menu
from tacman.style import PLAIN


class EnterRunsTests(unittest.TestCase):
    """Pressing Enter on a pick runs it. A trailing '?' opens the review screen first."""

    def setUp(self):
        self.addCleanup(lambda: setattr(menu, "STYLE", PLAIN))

    def session(self, *answers):
        out = io.StringIO()
        env = {"TACMAN_CATALOG": "/nonexistent/catalog.json"}
        with mock.patch.dict(os.environ, env), \
             mock.patch("builtins.input", side_effect=list(answers) + [EOFError()]) as keyboard, \
             contextlib.redirect_stdout(out):
            code = menu.main()
        return code, out.getvalue(), keyboard.call_count

    def test_enter_runs_it_with_no_queue_screen(self):
        code, text, asked = self.session("kernel", "q")
        self.assertEqual(code, 0)
        self.assertIn("[1/1] Kernel & hostname", text)
        self.assertIn("OK: Kernel & hostname", text)
        self.assertIn("Done: 1 ok, 0 failed.", text)
        self.assertNotIn("---- Run queue ----", text)
        self.assertNotIn("Commands: 'run' to execute", text)  # that help line belongs to the review screen
        self.assertEqual(asked, 2)  # the pick, and the 'press Enter to return' prompt: nothing else

    def test_several_picks_run_in_the_order_typed(self):
        _, text, _ = self.session("disk-usage kernel", "q")
        self.assertLess(text.index("[1/2] Disk usage"), text.index("[2/2] Kernel & hostname"))
        _, text, _ = self.session("kernel disk-usage", "q")
        self.assertLess(text.index("[1/2] Kernel & hostname"), text.index("[2/2] Disk usage"))

    def test_a_risky_pick_still_has_to_be_confirmed(self):
        code, text, _ = self.session("networking", "no", "q")
        self.assertIn("RISKY", text)
        self.assertIn("skipped by user", text)
        self.assertIn("nothing left to run", text)
        self.assertNotIn("[1/1]", text)

    def test_nothing_matched_asks_nothing_more(self):
        _, text, asked = self.session("zzzz", "q")
        self.assertIn("nothing matched", text)
        self.assertEqual(asked, 2)

    def test_a_question_mark_opens_the_review_screen_first(self):
        _, text, _ = self.session("kernel ?", "run", "", "q")
        self.assertIn("---- Run queue ----", text)
        self.assertIn("Commands: 'run' to execute", text)
        self.assertIn("OK: Kernel & hostname", text)

    def test_the_review_screen_can_reorder(self):
        _, text, _ = self.session("disk-usage kernel ?", "move 2 1", "run", "", "q")
        self.assertLess(text.index("[1/2] Kernel & hostname"), text.index("[2/2] Disk usage"))

    def test_leaving_the_review_screen_runs_nothing(self):
        _, text, _ = self.session("kernel ?", "quit", "q")
        self.assertIn("---- Run queue ----", text)
        self.assertNotIn("[1/1]", text)

    def test_a_lone_question_mark_matches_nothing(self):
        _, text, _ = self.session("?", "q")
        self.assertIn("nothing matched", text)
        self.assertNotIn("---- Run queue ----", text)


if __name__ == "__main__":
    unittest.main()
