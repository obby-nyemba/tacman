import io
import re
import unittest

from tacman.style import (BANNER, PLAIN, THEMES, Style, banner_lines, can_encode, color_depth,
                          color_enabled, make_style, rgb_to_256, strip_ansi)


class TTY(io.StringIO):
    encoding = "utf-8"

    def isatty(self):
        return True


class Pipe(io.StringIO):
    encoding = "utf-8"

    def isatty(self):
        return False


class AsciiTTY(TTY):
    encoding = "ascii"


class WhenToUseColorTests(unittest.TestCase):
    def test_only_in_a_real_terminal(self):
        self.assertTrue(color_enabled(TTY(), {}))
        self.assertFalse(color_enabled(Pipe(), {}))
        self.assertFalse(color_enabled(object(), {}))  # no isatty at all

    def test_no_color_variable_wins(self):
        self.assertFalse(color_enabled(TTY(), {"NO_COLOR": "1"}))
        self.assertTrue(color_enabled(TTY(), {"NO_COLOR": ""}))  # an empty value is ignored, per no-color.org

    def test_dumb_terminal_and_the_flag(self):
        self.assertFalse(color_enabled(TTY(), {"TERM": "dumb"}))
        self.assertFalse(color_enabled(TTY(), {}, no_color=True))

    def test_depth_follows_what_the_terminal_says(self):
        self.assertEqual(color_depth({"COLORTERM": "truecolor"}), 24)
        self.assertEqual(color_depth({"COLORTERM": "24bit"}), 24)
        self.assertEqual(color_depth({"COLORTERM": "TrueColor", "TERM": "xterm"}), 24)
        self.assertEqual(color_depth({"TERM": "xterm-256color"}), 8)
        self.assertEqual(color_depth({"TERM": "xterm"}), 4)
        self.assertEqual(color_depth({}), 4)
        self.assertEqual(color_depth({"COLORTERM": "truecolor", "TERM": "xterm-256color"}), 24)

    def test_make_style(self):
        self.assertIs(make_style(Pipe(), {"COLORTERM": "truecolor"}), PLAIN)
        style = make_style(TTY(), {"TERM": "xterm-256color"})
        self.assertEqual((style.enabled, style.depth), (True, 8))


class PaintTests(unittest.TestCase):
    def test_plain_style_returns_the_text_untouched(self):
        self.assertEqual(PLAIN.paint("hello", "ok"), "hello")
        self.assertEqual(Style(False, 24).paint("hello", "fail"), "hello")

    def test_empty_text_gets_no_codes(self):
        self.assertEqual(Style(True, 24).paint("", "ok"), "")

    def test_true_color_256_and_16_color_codes(self):
        self.assertEqual(Style(True, 24).paint("hi", "ok"), "\x1b[1;38;2;80;220;120mhi\x1b[0m")
        self.assertEqual(Style(True, 8).paint("hi", "risky"), "\x1b[1;38;5;%dmhi\x1b[0m" % rgb_to_256(255, 85, 85))
        self.assertEqual(Style(True, 4).paint("hi", "ok"), "\x1b[1;32mhi\x1b[0m")
        self.assertEqual(Style(True, 4).paint("hi", "number"), "\x1b[90mhi\x1b[0m")

    def test_a_role_with_only_bold(self):
        self.assertEqual(Style(True, 24).paint("hi", "bold"), "\x1b[1mhi\x1b[0m")

    def test_stripping_the_codes_always_gives_the_text_back(self):
        from tacman.style import ROLES
        for depth in (24, 8, 4):
            for role in ROLES:
                self.assertEqual(strip_ansi(Style(True, depth).paint("some text", role)), "some text", (depth, role))

    def test_rgb_to_256(self):
        self.assertEqual(rgb_to_256(0, 0, 0), 16)
        self.assertEqual(rgb_to_256(255, 255, 255), 231)
        self.assertEqual(rgb_to_256(255, 0, 0), 196)
        self.assertEqual(rgb_to_256(0, 229, 255), 45)
        self.assertEqual(rgb_to_256(128, 128, 128), 244)


class BannerTests(unittest.TestCase):
    def test_the_artwork_is_six_even_rows_that_fit_a_normal_terminal(self):
        self.assertEqual(len(BANNER), 6)
        self.assertEqual(len({len(row) for row in BANNER}), 1)
        self.assertLessEqual(len(BANNER[0]), 80)

    def test_plain_banner_is_just_the_artwork(self):
        self.assertEqual(banner_lines(PLAIN, TTY(), {}), BANNER)

    def test_colored_banner_is_the_same_artwork_with_codes(self):
        lines = banner_lines(Style(True, 24), TTY(), {})
        self.assertEqual([strip_ansi(l) for l in lines], BANNER)
        self.assertTrue(all("\x1b[" in l for l in lines))

    def test_the_color_fades_left_to_right_and_the_shadow_is_darker(self):
        row = banner_lines(Style(True, 24), TTY(), {})[0]
        first, last = row.split("\x1b[0m")[0], [p for p in row.split("\x1b[0m") if "█" in p][-1]
        self.assertNotEqual(first, last)
        solid = [p for p in row.split("\x1b[0m") if p.endswith("█")][0]
        shadow = [p for p in row.split("\x1b[0m") if p.endswith("╗")][0]
        self.assertIn("1;38;2;", solid)       # solid letters are bold
        self.assertNotIn("1;38;2;", shadow)   # shadow strokes are not

        def brightness(piece):
            return sum(int(n) for n in re.search(r"38;2;(\d+);(\d+);(\d+)m", piece).groups())

        self.assertLess(brightness(shadow), brightness(solid))  # same hue, darker

    def test_themes(self):
        style = Style(True, 24)
        neon = banner_lines(style, TTY(), {})
        self.assertNotEqual(banner_lines(style, TTY(), {"TACMAN_THEME": "matrix"}), neon)
        self.assertNotEqual(banner_lines(style, TTY(), {"TACMAN_THEME": "sunset"}), neon)
        self.assertEqual(banner_lines(style, TTY(), {"TACMAN_THEME": "MATRIX"}),
                         banner_lines(style, TTY(), {"TACMAN_THEME": "matrix"}))  # any case
        self.assertEqual(banner_lines(style, TTY(), {"TACMAN_THEME": "nope"}), neon)  # unknown: default
        self.assertEqual(set(THEMES), {"neon", "matrix", "sunset"})

    def test_a_terminal_that_cannot_show_blocks_gets_a_plain_word(self):
        self.assertEqual(banner_lines(PLAIN, AsciiTTY(), {}), ["TACMAN"])
        self.assertEqual(strip_ansi(banner_lines(Style(True, 24), AsciiTTY(), {})[0]), "TACMAN")

    def test_can_encode(self):
        self.assertTrue(can_encode(TTY(), "█╗"))
        self.assertFalse(can_encode(AsciiTTY(), "█╗"))
        self.assertTrue(can_encode(object(), "█╗"))  # unknown encoding: assume utf-8
        class BadCodec:
            encoding = "no-such-codec"

        self.assertFalse(can_encode(BadCodec(), "█"))


if __name__ == "__main__":
    unittest.main()
