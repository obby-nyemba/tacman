import unittest
from unittest import mock

from tests.test_plan_and_custom_cli import ROOT, USER, CliTestCase


class KeepSudoBase(CliTestCase):
    def run_recorded(self, *argv, run_queue_effect=None):
        """Run the CLI with the keep-alive and the queue replaced by recorders;
        returns (exit code, the order things were called in)."""
        manager = mock.Mock()
        with mock.patch("tacman.cli.SudoKeepAlive") as keeper_cls, \
             mock.patch("tacman.cli.run_queue", return_value=0, side_effect=run_queue_effect) as queue:
            manager.attach_mock(keeper_cls.return_value.start, "start")
            manager.attach_mock(keeper_cls.return_value.stop, "stop")
            manager.attach_mock(queue, "run_queue")
            code, _ = self.run_cli(*argv)
        return code, [c[0] for c in manager.mock_calls]


class KeepSudoAsNormalUserTests(KeepSudoBase):
    machine = USER

    def test_started_before_the_queue_and_stopped_after(self):
        code, order = self.run_recorded("run", "update-system", "--keep-sudo")
        self.assertEqual((code, order), (0, ["start", "run_queue", "stop"]))

    def test_started_when_only_one_of_several_jobs_needs_sudo(self):
        _, order = self.run_recorded("run", "kernel-hostname", "update-system", "--keep-sudo")
        self.assertEqual(order, ["start", "run_queue", "stop"])

    def test_stopped_even_when_the_queue_blows_up(self):
        code, order = self.run_recorded("run", "update-system", "--keep-sudo",
                                        run_queue_effect=RuntimeError("boom"))
        self.assertEqual(code, 1)  # reported as an `internal` error, still valid JSON
        self.assertEqual(order, ["start", "run_queue", "stop"])

    def test_not_started_without_the_flag(self):
        _, order = self.run_recorded("run", "update-system")
        self.assertEqual(order, ["run_queue"])

    def test_not_started_when_no_job_uses_sudo(self):
        _, order = self.run_recorded("run", "kernel-hostname", "--keep-sudo")
        self.assertEqual(order, ["run_queue"])

    def test_not_started_for_a_dry_run(self):
        _, order = self.run_recorded("run", "update-system", "--keep-sudo", "--dry-run")
        self.assertEqual(order, ["run_queue"])


class KeepSudoAsRootTests(KeepSudoBase):
    machine = ROOT

    def test_root_never_needs_it(self):
        _, order = self.run_recorded("run", "update-system", "--keep-sudo")
        self.assertEqual(order, ["run_queue"])


if __name__ == "__main__":
    unittest.main()
