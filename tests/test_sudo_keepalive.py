import subprocess
import threading
import time
import unittest
from types import SimpleNamespace

from tacman.sudo import DEFAULT_INTERVAL, RENEW_COMMAND, SudoKeepAlive


class FakeRun:
    """Stands in for subprocess.run and records how it was called."""

    def __init__(self, returncode=0, raises=None):
        self.returncode = returncode
        self.raises = raises
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.raises:
            raise self.raises
        return SimpleNamespace(returncode=self.returncode)


def wait_for(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return False


def keepalive_threads():
    return [t for t in threading.enumerate() if t.name == "tacman-sudo-keepalive"]


class KeepAliveTests(unittest.TestCase):
    def tearDown(self):
        self.assertEqual(keepalive_threads(), [], "a keep-alive thread was left running")

    def test_it_only_ever_runs_the_non_prompting_refresh_command(self):
        run = FakeRun()
        keeper = SudoKeepAlive(interval=0.01, run=run)
        keeper.start()
        self.assertTrue(wait_for(lambda: len(run.calls) >= 3))
        keeper.stop()
        self.assertEqual(RENEW_COMMAND, ["sudo", "-n", "-v"])  # -n: can never prompt
        for argv, kwargs in run.calls:
            self.assertEqual(argv, ["sudo", "-n", "-v"])
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)  # nothing can be typed into it
            self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
            self.assertIn("timeout", kwargs)  # a hung sudo can't hang the keep-alive

    def test_renewals_stop_when_stopped(self):
        run = FakeRun()
        keeper = SudoKeepAlive(interval=0.01, run=run)
        keeper.start()
        self.assertTrue(wait_for(lambda: len(run.calls) >= 2))
        keeper.stop()
        self.assertFalse(keeper.active)
        count = len(run.calls)
        time.sleep(0.08)
        self.assertEqual(len(run.calls), count)

    def test_the_first_renewal_waits_one_interval_and_stop_is_prompt(self):
        run = FakeRun()
        keeper = SudoKeepAlive(interval=30, run=run)
        keeper.start()
        time.sleep(0.05)
        self.assertEqual(run.calls, [])  # starts right after the user's own `sudo -v`
        began = time.monotonic()
        keeper.stop()
        self.assertLess(time.monotonic() - began, 2.0)  # doesn't sit out the 30 seconds

    def test_a_failed_renewal_makes_it_give_up_quietly(self):
        run = FakeRun(returncode=1)
        keeper = SudoKeepAlive(interval=0.01, run=run)
        keeper.start()
        self.assertTrue(wait_for(lambda: not keeper.active))
        self.assertTrue(keeper.failed)
        self.assertEqual(len(run.calls), 1)  # it does not keep hammering sudo
        keeper.stop()

    def test_errors_from_sudo_count_as_failure_and_never_escape(self):
        for error in (OSError("no sudo"), subprocess.TimeoutExpired("sudo", 10), subprocess.SubprocessError()):
            keeper = SudoKeepAlive(interval=0.01, run=FakeRun(raises=error))
            keeper.start()
            self.assertTrue(wait_for(lambda: not keeper.active), error)
            self.assertTrue(keeper.failed)
            keeper.stop()

    def test_starting_twice_runs_one_thread(self):
        keeper = SudoKeepAlive(interval=30, run=FakeRun())
        keeper.start()
        keeper.start()
        self.assertEqual(len(keepalive_threads()), 1)
        keeper.stop()

    def test_stop_is_safe_without_start_and_twice(self):
        keeper = SudoKeepAlive(run=FakeRun())
        keeper.stop()
        keeper.start()
        keeper.stop()
        keeper.stop()
        self.assertFalse(keeper.active)

    def test_it_can_be_restarted_and_a_restart_clears_the_failure(self):
        keeper = SudoKeepAlive(interval=0.01, run=FakeRun(returncode=1))
        keeper.start()
        self.assertTrue(wait_for(lambda: keeper.failed))
        keeper.stop()
        keeper._run = FakeRun(returncode=0)
        keeper.start()
        self.assertTrue(keeper.active)
        self.assertFalse(keeper.failed)
        keeper.stop()

    def test_the_thread_is_a_daemon_so_it_can_never_block_exit(self):
        keeper = SudoKeepAlive(interval=30, run=FakeRun())
        keeper.start()
        self.assertTrue(all(t.daemon for t in keepalive_threads()))
        keeper.stop()

    def test_context_manager_starts_and_stops(self):
        with SudoKeepAlive(interval=30, run=FakeRun()) as keeper:
            self.assertTrue(keeper.active)
        self.assertFalse(keeper.active)

    def test_interval_is_short_enough_for_one_minute_sudo_timeouts(self):
        self.assertLess(DEFAULT_INTERVAL, 60)

    def test_fresh_keeper_has_the_expected_flags(self):
        keeper = SudoKeepAlive(run=FakeRun())
        self.assertEqual((keeper.active, keeper.failed, keeper.declined), (False, False, False))


if __name__ == "__main__":
    unittest.main()
