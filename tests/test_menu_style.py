import contextlib
import io
import os
import unittest
from unittest import mock

from tacman import __version__, menu
from tacman.style import BANNER, PLAIN, Style, strip_ansi
from tests.test_plan_and_custom_cli import CliTestCase
from tests.test_style import AsciiTTY, Pipe, TTY


def entry(id_, name, category="Disk", sudo=False, risky=False, description="a description"):
    return {"id": id_, "name": name, "category": category, "sudo": sudo, "risky": risky,
            "description": description, "command": "true", "params": [], "source": "builtin"}


ENTRIES = [entry("a", "Plain thing"), entry("b", "Needs sudo", sudo=True),
           entry("c", "Dangerous", sudo=True, risky=True), entry("d", "Other", category="Network")]


def printed(func, *args, style=PLAIN):
    out = io.StringIO()
    with mock.patch.object(menu, "STYLE", style), contextlib.redirect_stdout(out):
        func(*args)
    return out.getvalue()


class MenuListTests(unittest.TestCase):
    def test_plain_menu_is_exactly_the_old_layout(self):
        expected = "\n== Disk ==\n"
        for number, e in enumerate(ENTRIES[:3], 1):
            flags = ("[sudo] " if e["sudo"] else "") + ("[RISKY] " if e["risky"] else "")
            expected += "  %3d. %-26s %-15s%s\n" % (number, e["name"], flags, e["description"])
        expected += "\n== Network ==\n  %3d. %-26s %-15s%s\n" % (4, "Other", "", "a description")
        self.assertEqual(printed(menu.print_menu, ENTRIES), expected)

    def test_colored_menu_has_the_same_text_and_the_right_colors(self):
        plain = printed(menu.print_menu, ENTRIES)
        colored = printed(menu.print_menu, ENTRIES, style=Style(True, 24))
        self.assertEqual(strip_ansi(colored), plain)  # nothing moved: columns still line up
        self.assertIn("\x1b[38;2;255;200;60m[sudo]", colored)       # yellow
        self.assertIn("\x1b[1;38;2;255;85;85m[RISKY]", colored)     # bold red
        self.assertIn("\x1b[1;38;2;200;120;255m== Disk ==", colored)  # purple heading


class SystemBoxTests(unittest.TestCase):
    INFO = {"distro_name": "Arch Linux", "distro_id": "arch", "id_like": [], "pkg_manager": "pacman",
            "is_root": False, "sudo_cached": False, "supported": True}

    def box(self, **changes):
        with mock.patch.object(menu, "STYLE", PLAIN), mock.patch.object(menu.sys, "stdout", TTY()):
            return menu.system_box(dict(self.INFO, **changes), 31)

    def test_rows(self):
        lines = self.box()
        self.assertEqual(lines[0], "[ SYSTEM ]")
        self.assertEqual(lines[2:], ["Distro          : Arch Linux (arch)", "Package manager : pacman",
                                      "Commands        : 31 available", "sudo            : locked - will ask when needed"])

    def test_sudo_states(self):
        self.assertIn("unlocked", self.box(sudo_cached=True)[-1])
        self.assertIn("running as root", self.box(is_root=True, sudo_cached=True)[-1])

    def test_derivative_distros_and_missing_package_manager(self):
        self.assertIn("Linux Mint (linuxmint), like ubuntu debian",
                      self.box(distro_name="Linux Mint", distro_id="linuxmint", id_like=["ubuntu", "debian"])[2])
        self.assertIn("none found", self.box(pkg_manager=None)[3])

    def test_divider_falls_back_to_ascii(self):
        with mock.patch.object(menu, "STYLE", PLAIN), mock.patch.object(menu.sys, "stdout", AsciiTTY()):
            self.assertEqual(menu.system_box(self.INFO, 31)[1], "-" * 44)

    def test_colored_box_has_the_same_text(self):
        plain = self.box()
        with mock.patch.object(menu, "STYLE", Style(True, 24)), mock.patch.object(menu.sys, "stdout", TTY()):
            colored = menu.system_box(self.INFO, 31)
        self.assertEqual([strip_ansi(l) for l in colored], plain)
        self.assertIn("\x1b[1;38;2;255;200;60m", colored[-1])  # a locked sudo is a yellow warning


class StartScreenTests(unittest.TestCase):
    INFO = SystemBoxTests.INFO

    def screen(self, stream, info=None):
        out = stream
        with mock.patch.object(menu, "STYLE", PLAIN), contextlib.redirect_stdout(out):
            menu.show_start_screen(info or self.INFO, 31)
        return out.getvalue()

    def test_banner_only_in_a_terminal(self):
        self.assertIn(BANNER[0], self.screen(TTY()))
        self.assertNotIn(BANNER[0], self.screen(Pipe()))

    def test_tagline_version_and_box_are_always_there(self):
        for stream in (TTY(), Pipe()):
            text = self.screen(stream)
            self.assertIn("Pick Linux commands from a menu instead of typing them", text)
            self.assertIn("v%s  |  Debian & Arch  |  type 'q' to quit" % __version__, text)
            self.assertIn("[ SYSTEM ]", text)

    def test_unsupported_distro_gets_a_note(self):
        text = self.screen(Pipe(), dict(self.INFO, supported=False))
        self.assertIn("this distro isn't supported yet", text)
        self.assertNotIn("isn't supported", self.screen(Pipe()))


class RealSessionTests(unittest.TestCase):
    """Whole menu sessions, with the real engine behind them."""

    def setUp(self):
        self.addCleanup(lambda: setattr(menu, "STYLE", PLAIN))

    def session(self, stream, answers, env=None, **kwargs):
        base = {"TACMAN_CATALOG": "/nonexistent/catalog.json", "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        base.update(env or {})
        with mock.patch.dict(os.environ, base), \
             mock.patch("builtins.input", side_effect=list(answers) + [EOFError()]), \
             contextlib.redirect_stdout(stream):
            os.environ.pop("NO_COLOR", None) if "NO_COLOR" not in (env or {}) else None
            code = menu.main(**kwargs)
        return code, stream.getvalue()

    def test_true_color_terminal(self):
        code, text = self.session(TTY(), ["q"])
        self.assertEqual(code, 0)
        self.assertIn("\x1b[", text)
        self.assertIn("38;2;", text)
        self.assertIn(BANNER[0], strip_ansi(text))
        self.assertIs(menu.STYLE, PLAIN)  # switched back on exit

    def test_no_color_variable_keeps_the_banner_but_drops_the_colors(self):
        code, text = self.session(TTY(), ["q"], env={"NO_COLOR": "1"})
        self.assertNotIn("\x1b[", text)
        self.assertIn(BANNER[0], text)

    def test_no_color_option(self):
        code, text = self.session(TTY(), ["q"], no_color=True)
        self.assertNotIn("\x1b[", text)
        self.assertIn(BANNER[0], text)

    def test_piped_output_has_no_banner_and_no_codes(self):
        code, text = self.session(Pipe(), ["q"])
        self.assertNotIn("\x1b[", text)
        self.assertNotIn(BANNER[0], text)
        self.assertIn("[ SYSTEM ]", text)

    def test_theme_changes_the_banner_colors(self):
        _, neon = self.session(TTY(), ["q"])
        _, matrix = self.session(TTY(), ["q"], env={"TACMAN_THEME": "matrix"})
        self.assertNotEqual(neon, matrix)
        self.assertEqual(strip_ansi(neon), strip_ansi(matrix))

    def test_a_colored_run_reads_the_same_once_the_codes_are_removed(self):
        _, colored = self.session(TTY(), ["kernel", "run", "q"])
        text = strip_ansi(colored)
        self.assertIn("[1/1] Kernel & hostname", text)
        self.assertIn("OK: Kernel & hostname", text)
        self.assertIn("Done: 1 ok, 0 failed.", text)
        self.assertIn("\x1b[1;38;2;80;220;120mOK: Kernel & hostname", colored)  # green and bold


class MenuOptionTests(CliTestCase):
    def test_no_color_option_reaches_the_menu(self):
        with mock.patch("tacman.menu.main", return_value=0) as menu_main:
            code, _ = self.run_cli("menu", "--no-color")
        self.assertEqual(code, 0)
        menu_main.assert_called_once_with(no_color=True)

    def test_default_is_colors_allowed(self):
        with mock.patch("tacman.menu.main", return_value=0) as menu_main:
            self.run_cli("menu")
        menu_main.assert_called_once_with(no_color=False)

    def test_bare_command_in_a_terminal_opens_the_menu_with_colors_allowed(self):
        with mock.patch("tacman.cli._interactive", return_value=True), \
             mock.patch("tacman.menu.main", return_value=0) as menu_main:
            self.run_cli()
        menu_main.assert_called_once_with(no_color=False)


if __name__ == "__main__":
    unittest.main()
