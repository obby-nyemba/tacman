import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest import mock

from tacman import menu


class FakeKeeper:
    def __init__(self, active=False, declined=False):
        self.active, self.declined, self.started = active, declined, 0

    def start(self):
        self.active = True
        self.started += 1


SUDO_JOB = {"id": "update-system", "name": "Update system", "sudo": True}
PLAIN_JOB = {"id": "uptime-load", "name": "Uptime & load", "sudo": False}


class EnsureSudoTests(unittest.TestCase):
    def ensure(self, queue, keeper, info, answers=(), sudo_v_returncode=0):
        """Run menu.ensure_sudo with a scripted engine, keyboard and `sudo -v`."""
        out = io.StringIO()
        info_call = mock.Mock(side_effect=info if isinstance(info, Exception) else None,
                              return_value=None if isinstance(info, Exception) else info)
        with mock.patch("tacman.menu.call", info_call), \
             mock.patch("builtins.input", side_effect=list(answers) + [EOFError()]) as keyboard, \
             mock.patch("tacman.menu.subprocess.run",
                        return_value=SimpleNamespace(returncode=sudo_v_returncode)) as sudo_v, \
             contextlib.redirect_stdout(out):
            menu.ensure_sudo(queue, keeper)
        return SimpleNamespace(text=out.getvalue(), asked=keyboard.call_count, sudo_v=sudo_v.call_args_list,
                               info_calls=info_call.call_count)

    def test_nothing_to_do_when_no_job_needs_sudo(self):
        keeper = FakeKeeper()
        seen = self.ensure([PLAIN_JOB], keeper, {"is_root": False, "sudo_cached": False})
        self.assertEqual((seen.info_calls, seen.asked, keeper.started), (0, 0, 0))

    def test_root_is_never_asked(self):
        keeper = FakeKeeper()
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": True, "sudo_cached": True})
        self.assertEqual((seen.asked, keeper.started), (0, 0))

    def test_not_cached_yes_asks_sudo_for_the_password_then_keeps_it_unlocked(self):
        keeper = FakeKeeper()
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": False}, answers=[""])
        self.assertEqual(seen.sudo_v, [mock.call(["sudo", "-v"])])  # sudo itself asks; Tacman never sees it
        self.assertEqual(keeper.started, 1)
        self.assertIn("password isn't cached", seen.text)
        self.assertIn("stay unlocked until you quit", seen.text)

    def test_not_cached_no_leaves_everything_alone(self):
        keeper = FakeKeeper()
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": False}, answers=["n"])
        self.assertEqual((seen.sudo_v, keeper.started, keeper.declined), ([], 0, True))

    def test_a_failed_sudo_v_does_not_start_the_keep_alive(self):
        keeper = FakeKeeper()
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": False},
                           answers=["y"], sudo_v_returncode=1)
        self.assertEqual(keeper.started, 0)
        self.assertIn("did not succeed", seen.text)

    def test_cached_yes_keeps_it_unlocked_without_asking_for_the_password_again(self):
        keeper = FakeKeeper()
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": True}, answers=["yes"])
        self.assertEqual((seen.sudo_v, keeper.started), ([], 1))

    def test_cached_no_is_remembered_and_not_asked_again(self):
        keeper = FakeKeeper()
        self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": True}, answers=["n"])
        self.assertTrue(keeper.declined)
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": True})  # no answers left
        self.assertEqual((seen.asked, keeper.started), (0, 0))

    def test_a_missing_password_is_still_asked_for_after_an_earlier_no(self):
        keeper = FakeKeeper(declined=True)
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": False}, answers=[""])
        self.assertEqual((seen.asked, keeper.started), (1, 1))

    def test_already_running_means_no_prompt(self):
        keeper = FakeKeeper(active=True)
        seen = self.ensure([SUDO_JOB], keeper, {"is_root": False, "sudo_cached": True})
        self.assertEqual((seen.asked, keeper.started), (0, 0))

    def test_an_engine_error_is_ignored(self):
        keeper = FakeKeeper()
        seen = self.ensure([SUDO_JOB], keeper, menu.EngineError("engine down"))
        self.assertEqual((seen.asked, keeper.started), (0, 0))


if __name__ == "__main__":
    unittest.main()
