import os
import shutil
import stat
import subprocess
import tempfile
import unittest

from tacman.catalog import _load_builtin_raw, load_catalog
from tacman.detect import Machine

DEBIAN = Machine(distro_id="debian", family="debian", pkg_manager="apt")
ARCH = Machine(distro_id="arch", family="arch", pkg_manager="pacman")
IDS = ["top-memory-processes", "top-memory-programs", "watch-memory"]


def command(entry_id):
    return {r["id"]: r for r in _load_builtin_raw()}[entry_id]["command"]


def ps_works():
    """True only where a real, working GNU ps exists (the minimal Debian image has none)."""
    if not shutil.which("ps"):
        return False
    try:
        return subprocess.run(["ps", "-eo", "pid=,rss=,comm=", "--sort=-rss"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


class FakeTools:
    """A folder of fake commands placed first on PATH, so these tests don't need procps
    (the minimal Debian image used in CI has no `ps` or `free`)."""

    def __init__(self, testcase):
        tmp = tempfile.TemporaryDirectory()
        testcase.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def add(self, name, body):
        path = os.path.join(self.dir, name)
        with open(path, "w") as handle:
            handle.write("#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)

    def run(self, shell_command):
        env = dict(os.environ, PATH=self.dir + os.pathsep + os.environ["PATH"])
        return subprocess.run(["sh", "-c", shell_command], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True)


class CatalogTests(unittest.TestCase):
    def test_the_entries_are_in_the_catalog_for_both_families(self):
        for machine in (DEBIAN, ARCH):
            entries = {e.id: e for e in load_catalog(machine, "/nonexistent/catalog.json")}
            for entry_id in IDS:
                e = entries[entry_id]
                self.assertEqual((e.category, e.sudo, e.risky, e.params), ("Memory", False, False, []), entry_id)

    def test_they_sit_at_the_end_so_the_existing_numbers_do_not_move(self):
        cats = [e.category for e in load_catalog(DEBIAN, "/nonexistent/catalog.json")]
        first = cats.index("Memory")
        self.assertEqual(cats[first:first + 3], ["Memory"] * 3)   # one block of three...
        self.assertEqual(cats[first - 1], "Services")             # ...right after the original groups

    def test_valid_shell_syntax(self):
        for entry_id in IDS:
            result = subprocess.run(["sh", "-n", "-c", command(entry_id)], stderr=subprocess.PIPE,
                                    universal_newlines=True)
            self.assertEqual(result.returncode, 0, entry_id + ": " + result.stderr)

    def test_watch_is_30_readings_two_seconds_apart(self):
        cmd = command("watch-memory")
        self.assertEqual(cmd.count("-lt 30"), 2)   # 30 readings...
        self.assertEqual(cmd.count("sleep 2"), 1)  # ...2 seconds apart = about a minute


class WatchMemoryTests(unittest.TestCase):
    def watch(self, readings, available):
        tools = FakeTools(self)
        counter = os.path.join(tools.dir, "count")
        cases = "".join("%d) a=%d;; " % (i + 2, v) for i, v in enumerate(available))  # call 1 is the total
        tools.add("free", 'n=$(cat "%s" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "%s"\n'
                          'case $n in %s *) a=9999;; esac\n'
                          'echo "              total used free shared buff/cache available"\n'
                          'echo "Mem:          4000  900  100  0  200  $a"\n' % (counter, counter, cases))
        cmd = command("watch-memory").replace("-lt 30", "-lt %d" % readings).replace("sleep 2", "sleep 0")
        return tools.run(cmd)

    def test_readings_and_the_lowest_value(self):
        result = self.watch(4, [3000, 1200, 2500, 2800])
        self.assertEqual(result.returncode, 0, result.stderr)  # a finished watch counts as success
        lines = result.stdout.splitlines()
        self.assertIn("(of 4000 MB)", lines[0])
        samples = [l for l in lines if "available" in l and l[:2].isdigit()]
        self.assertEqual(len(samples), 4)
        self.assertTrue(all(len(l.split()) == 4 and l.split()[1] == "available" for l in samples))
        self.assertEqual([l.split()[2] for l in samples], ["3000", "1200", "2500", "2800"])
        self.assertEqual(lines[-1], "Lowest available: 1200 MB")

    def test_a_single_reading(self):
        result = self.watch(1, [777])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.splitlines()[-1], "Lowest available: 777 MB")


class TopMemoryTests(unittest.TestCase):
    def test_top_processes_formats_size_and_keeps_names_with_spaces(self):
        tools = FakeTools(self)
        tools.add("ps", "cat <<'EOF'\n  PID USER       RSS COMMAND\n 20 alice     4096 firefox\n"
                        " 21 alice     2048 Web Content\n  1 root       512 bash\nEOF\n")
        result = tools.run(command("top-memory-processes"))
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0].split(), ["PID", "USER", "MEMORY", "COMMAND"])
        self.assertEqual(lines[1].split(), ["20", "alice", "4.0", "MB", "firefox"])
        self.assertEqual(lines[2].split(), ["21", "alice", "2.0", "MB", "Web", "Content"])
        self.assertEqual(lines[3].split(), ["1", "root", "0.5", "MB", "bash"])

    def test_top_programs_adds_up_all_processes_of_a_program(self):
        tools = FakeTools(self)
        tools.add("ps", "cat <<'EOF'\n 4096 firefox\n 1024 Web Content\n 1024 Web Content\n  512 bash\nEOF\n")
        result = tools.run(command("top-memory-programs"))
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [l.split() for l in result.stdout.splitlines()]
        self.assertEqual(lines[0], ["4.0", "MB", "1", "proc", "firefox"])
        self.assertEqual(lines[1], ["2.0", "MB", "2", "proc", "Web", "Content"])  # two processes, one program
        self.assertEqual(lines[2], ["0.5", "MB", "1", "proc", "bash"])

    @unittest.skipUnless(ps_works(), "needs a working ps (not in the minimal Debian image)")
    def test_the_real_commands_run_here(self):
        for entry_id in ("top-memory-processes", "top-memory-programs"):
            result = subprocess.run(["sh", "-c", command(entry_id)], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(result.returncode, 0, entry_id + ": " + result.stderr)
            self.assertTrue(result.stdout.strip(), entry_id)


if __name__ == "__main__":
    unittest.main()
