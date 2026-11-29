import contextlib
import io
import subprocess
import sys
import unittest
from unittest import mock

from tacman import __version__, cli, menu
from tacman.detect import Machine
from tacman.runner import unsafe_params
from tests.test_plan_and_custom_cli import CliTestCase

PKG = [{"name": "package", "prompt": "package name", "required": True}]


class UnsafeParamsTests(unittest.TestCase):
    def test_values_starting_with_a_dash_are_flagged(self):
        values = {"a": "-y", "b": "--force", "c": "-", "d": "htop", "e": "my-service", "f": "a-b-", "g": " -y"}
        self.assertEqual(unsafe_params(values), ["a", "b", "c"])  # a leading space makes it an ordinary word

    def test_nothing_to_flag(self):
        self.assertEqual(unsafe_params({}), [])
        self.assertEqual(unsafe_params({"x": ""}), [])


class SafeParamCliTests(CliTestCase):
    def test_run_refuses_a_value_that_looks_like_an_option(self):
        for flags in ((), ("--dry-run",)):  # a dry run is refused too: it shows what would be run
            code, lines = self.run_cli("run", "install-package", "--param", "package=--force", *flags)
            self.assertEqual(code, 2)
            self.assertEqual(len(lines), 1)  # one error object, no queue events: nothing ran
            error = lines[0]["error"]
            self.assertEqual(error["code"], "invalid_param")
            self.assertEqual(error["details"]["params"], [{"id": "install-package", "name": "package"}])

    def test_plan_refuses_it_too(self):
        self.err(["plan", "install-package", "--param", "package=-y"], 2, "invalid_param")

    def test_namespaced_values_are_checked(self):
        self.err(["plan", "install-package", "--param", "install-package.package=-y"], 2, "invalid_param")

    def test_only_the_offending_param_is_named(self):
        error = self.err(["plan", "install-package", "remove-package",
                          "--param", "install-package.package=htop", "--param", "remove-package.package=-y"],
                         2, "invalid_param")
        self.assertEqual(error["details"]["params"], [{"id": "remove-package", "name": "package"}])

    def test_dashes_inside_a_value_are_fine(self):
        data = self.ok("plan", "install-package", "--param", "package=lib32-gcc-libs")
        self.assertEqual(data["jobs"][0]["command"], "apt install -y lib32-gcc-libs")

    def test_a_missing_param_is_reported_before_an_unsafe_one(self):
        self.err(["run", "install-package", "remove-package", "--param", "remove-package.package=-y"],
                 2, "missing_param")

    def test_custom_command_text_may_still_start_with_a_dash(self):
        # the rule is about param values, not about the command text you write yourself
        entry = self.ok("custom", "add", "--name", "Dash", "--command=-weird command")
        self.assertEqual(entry["command"], "-weird command")


class MenuSafeParamTests(unittest.TestCase):
    def test_the_menu_refuses_such_values_and_asks_again(self):
        entry = {"id": "install-package", "name": "Install package", "params": PKG}
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=["-y", "--force", "htop"]), contextlib.redirect_stdout(out):
            params = menu.collect_params([entry])
        self.assertEqual(params, {"install-package.package": "htop"})
        self.assertEqual(out.getvalue().count("can't start with '-'"), 2)


class VersionTests(unittest.TestCase):
    def test_version_flag_prints_plain_text_and_exits_cleanly(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            cli.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(out.getvalue(), "tacman %s\n" % __version__)

    def test_version_flag_in_a_real_process(self):
        result = subprocess.run([sys.executable, "-m", "tacman", "--version"],
                                stdout=subprocess.PIPE, text=True)
        self.assertEqual((result.returncode, result.stdout), (0, "tacman %s\n" % __version__))

    def test_info_reports_the_same_version(self):
        self.assertEqual(Machine().to_dict()["engine_version"], __version__)


if __name__ == "__main__":
    unittest.main()
