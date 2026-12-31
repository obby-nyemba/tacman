"""Tests for the 15 commands added in 0.6.0 (Package info, Processes, Security).

Every behaviour test uses fake tools or temporary files, so nothing here depends on
what is installed (the minimal Debian image in CI has no ps, free, sshd, ufw...) and
nothing touches the real system.
"""
import os
import re
import stat
import subprocess
import tempfile
import unittest

from tacman.catalog import _load_builtin_raw, load_catalog
from tacman.detect import Machine
from tacman.runner import fill_params
from tacman.catalog import Entry

DEBIAN = Machine(distro_id="debian", family="debian", pkg_manager="apt")
ARCH = Machine(distro_id="arch", family="arch", pkg_manager="pacman")

EXPECTED = {   # id: (category, needs sudo)
    "recent-installs": ("Package info", False), "package-info": ("Package info", False),
    "file-owner": ("Package info", False), "pending-updates": ("Package info", False),
    "top-cpu-processes": ("Processes", False), "zombie-processes": ("Processes", False),
    "process-tree": ("Processes", False),
    "failed-logins": ("Security", True), "suid-files": ("Security", False),
    "world-writable-files": ("Security", False), "ssh-settings": ("Security", True),
    "docker-group": ("Security", False), "login-users": ("Security", False),
    "empty-passwords": ("Security", True), "firewall-status": ("Security", True),
}


def raw(entry_id):
    return {r["id"]: r for r in _load_builtin_raw()}[entry_id]


def cmd(entry_id, pm=None):
    r = raw(entry_id)
    return r["commands"][pm] if "commands" in r else r["command"]


class Sandbox:
    """A temp folder; fake commands in a bin/ folder; run commands with PATH under control."""

    def __init__(self, testcase):
        tmp = tempfile.TemporaryDirectory()
        testcase.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.bin = os.path.join(self.root, "bin")
        os.mkdir(self.bin)

    def fake(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as handle:
            handle.write("#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)

    def file(self, name, text, mode=None):
        path = os.path.join(self.root, name)
        with open(path, "w") as handle:
            handle.write(text)
        if mode is not None:
            os.chmod(path, mode)
        return path

    def run(self, command, only_fakes=False, empty_path=False):
        """Run through sh. only_fakes: PATH is just the fake folder. empty_path: PATH holds nothing at all."""
        if empty_path:
            path = os.path.join(self.root, "nothing")
            os.mkdir(path) if not os.path.isdir(path) else None
        elif only_fakes:
            path = self.bin
        else:
            path = self.bin + os.pathsep + os.environ["PATH"]
        return subprocess.run(["/bin/sh", "-c", command], env=dict(os.environ, PATH=path),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)


class CatalogTests(unittest.TestCase):
    def test_all_fifteen_are_there_for_both_families_with_the_right_flags(self):
        for machine in (DEBIAN, ARCH):
            entries = {e.id: e for e in load_catalog(machine, "/nonexistent/catalog.json")}
            for entry_id, (category, sudo) in EXPECTED.items():
                e = entries[entry_id]
                self.assertEqual((e.category, e.sudo, e.risky), (category, sudo, False), entry_id)
        self.assertEqual(len(EXPECTED), 15)

    def test_new_groups_sit_after_the_old_ones_so_existing_numbers_do_not_move(self):
        cats = [e.category for e in load_catalog(DEBIAN, "/nonexistent/catalog.json")]
        order = []
        for c in cats:
            if not order or order[-1] != c:
                order.append(c)
        self.assertEqual(order[-5:], ["Services", "Memory", "Package info", "Processes", "Security"])
        self.assertGreaterEqual(len(cats), 49)

    def test_only_the_two_that_need_input_take_params(self):
        for entry_id in EXPECTED:
            params = [p["name"] for p in raw(entry_id).get("params", [])]
            self.assertEqual(params, {"package-info": ["package"], "file-owner": ["file"]}.get(entry_id, []), entry_id)

    def test_package_commands_cover_both_families(self):
        for entry_id in ("recent-installs", "package-info", "file-owner", "pending-updates"):
            self.assertEqual(set(raw(entry_id)["commands"]), {"apt", "pacman"}, entry_id)

    def test_every_variant_is_valid_shell(self):
        for entry_id in EXPECTED:
            r = raw(entry_id)
            for pm, command in (r["commands"].items() if "commands" in r else [("any", r["command"])]):
                result = subprocess.run(["sh", "-n", "-c", command], stderr=subprocess.PIPE, universal_newlines=True)
                self.assertEqual(result.returncode, 0, "%s (%s): %s" % (entry_id, pm, result.stderr))

    def test_all_fifteen_only_read(self):
        """No command may change anything: no rm/mv/chmod/kill/install/remove, no writing to files."""
        forbidden = re.compile(r"\b(rm|mv|dd|chmod|chown|kill|pkill|mkfs|tee|touch|reboot|shutdown)\b"
                               r"|apt (install|remove|purge|upgrade)|pacman -(S |Sy|R|U )|systemctl (start|stop|restart|enable|disable)")
        for entry_id in EXPECTED:
            r = raw(entry_id)
            for command in (r["commands"].values() if "commands" in r else [r["command"]]):
                self.assertIsNone(forbidden.search(command), entry_id)
                leftover = command.replace("2>&1", "").replace("2>/dev/null", "").replace(">/dev/null", "")
                self.assertNotIn(">", leftover, entry_id + " writes somewhere")


class PackageInfoTests(unittest.TestCase):
    def test_recent_installs_apt_shows_the_last_20_installs_in_time_order(self):
        sb = Sandbox(self)
        lines = ["2026-12-01 10:00:%02d install pkg%d:amd64 <none> 1.0" % (i, i) for i in range(1, 26)]
        lines += ["2026-12-01 11:00:00 upgrade other:amd64 1.0 1.1", "2026-12-01 11:00:01 status installed pkg3:amd64 1.0"]
        log = sb.file("dpkg.log", "\n".join(lines) + "\n")
        command = cmd("recent-installs", "apt").replace("/var/log/dpkg.log.1", sb.root + "/missing.log").replace("/var/log/dpkg.log", log)
        result = sb.run(command)
        out = result.stdout.splitlines()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(out), 20)
        self.assertTrue(all(" install " in l for l in out))
        self.assertIn("pkg6:amd64", out[0])
        self.assertIn("pkg25:amd64", out[-1])

    def test_recent_installs_pacman_shows_only_installs_not_upgrades(self):
        sb = Sandbox(self)
        lines = ["[2026-12-01T10:00:%02d+0000] [ALPM] installed pkg%d (1.0)" % (i, i) for i in range(1, 26)]
        lines += ["[2026-12-01T11:00:00+0000] [ALPM] upgraded other (1.0 -> 1.1)", "[2026-12-01T11:00:01+0000] [PACMAN] Running 'pacman -Syu'"]
        log = sb.file("pacman.log", "\n".join(lines) + "\n")
        result = sb.run(cmd("recent-installs", "pacman").replace("/var/log/pacman.log", log))
        out = result.stdout.splitlines()
        self.assertEqual((result.returncode, len(out)), (0, 20))
        self.assertIn("pkg6 ", out[0])
        self.assertIn("pkg25 ", out[-1])
        self.assertNotIn("upgraded", result.stdout)

    def test_a_missing_or_empty_log_says_so(self):
        sb = Sandbox(self)
        result = sb.run(cmd("recent-installs", "apt").replace("/var/log/dpkg.log", sb.root + "/no"))
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "No install records found in the package log"))
        result = sb.run(cmd("recent-installs", "pacman").replace("/var/log/pacman.log", sb.file("empty.log", "")))
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "No install records found in the package log"))

    def test_package_info_asks_the_right_tool(self):
        sb = Sandbox(self)
        sb.fake("apt", 'echo "apt $*"\n')
        out = sb.run(fill_params(self.entry("package-info", "apt"), {"package": "htop"})).stdout
        self.assertEqual(out.strip(), "apt show htop")

    def test_package_info_pacman_falls_back_to_the_repos(self):
        sb = Sandbox(self)
        sb.fake("pacman", 'echo "pacman $*"; [ "$1" = "-Qi" ] && exit 1; exit 0\n')  # -Qi (installed) fails, -Si works
        out = sb.run(fill_params(self.entry("package-info", "pacman"), {"package": "htop"})).stdout
        self.assertEqual(out.splitlines(), ["pacman -Qi htop", "pacman -Si htop"])
        sb.fake("pacman", 'echo "pacman $*"\n')  # installed: only one call
        out = sb.run(fill_params(self.entry("package-info", "pacman"), {"package": "htop"})).stdout
        self.assertEqual(out.splitlines(), ["pacman -Qi htop"])

    def test_file_owner_keeps_a_path_with_a_space_as_one_argument(self):
        sb = Sandbox(self)
        sb.fake("dpkg", 'echo "$# args: $*"\n')
        sb.fake("pacman", 'echo "$# args: $*"\n')
        self.assertEqual(sb.run(fill_params(self.entry("file-owner", "apt"), {"file": "/tmp/a b"})).stdout.strip(), "2 args: -S /tmp/a b")
        self.assertEqual(sb.run(fill_params(self.entry("file-owner", "pacman"), {"file": "/tmp/a b"})).stdout.strip(), "2 args: -Qo /tmp/a b")

    def test_file_owner_apt_falls_back_to_the_real_path_behind_a_symlink(self):
        """On systems where /bin is a link to /usr/bin, dpkg only knows the real path."""
        sb = Sandbox(self)
        real = sb.file("real-file", "x")
        link = os.path.join(sb.root, "a link")
        os.symlink(real, link)
        sb.fake("dpkg", '[ "$2" = "%s" ] && { echo "owner-pkg: $2"; exit 0; }; echo "dpkg: no path found" >&2; exit 1\n' % real)
        out = sb.run(fill_params(self.entry("file-owner", "apt"), {"file": link}))
        self.assertEqual((out.returncode, out.stdout.strip()), (0, "owner-pkg: " + real))
        out = sb.run(fill_params(self.entry("file-owner", "apt"), {"file": real}))  # the plain path still works first time
        self.assertEqual(out.stdout.strip(), "owner-pkg: " + real)

    def test_pending_updates_with_nothing_to_update_is_still_a_success(self):
        sb = Sandbox(self)
        sb.fake("pacman", "exit 1\n")  # pacman -Qu exits 1 when there is nothing to update
        self.assertEqual(sb.run(cmd("pending-updates", "pacman")).returncode, 0)
        sb.fake("apt", 'echo "Listing..."; echo "htop/stable 3.3 amd64 [upgradable from: 3.2]"; echo "WARNING: noise" >&2\n')
        result = sb.run(cmd("pending-updates", "apt"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("htop/stable", result.stdout)
        self.assertEqual(result.stderr, "")  # the apt warning is hidden

    @staticmethod
    def entry(entry_id, pm):
        r = raw(entry_id)
        return Entry(id=entry_id, name=entry_id, description="", category="x", command=r["commands"][pm], params=r["params"])


class ProcessTests(unittest.TestCase):
    def test_top_cpu_formats_the_table_and_keeps_names_with_spaces(self):
        sb = Sandbox(self)
        sb.fake("ps", "cat <<'EOF'\n  PID USER     %CPU COMMAND\n 20 alice    45.5 firefox\n 21 alice    12.0 Web Content\n  1 root      0.1 bash\nEOF\n")
        out = sb.run(cmd("top-cpu-processes"), only_fakes=False).stdout.splitlines()
        self.assertEqual(out[0].split(), ["PID", "USER", "CPU%", "COMMAND"])
        self.assertEqual(out[1].split(), ["20", "alice", "45.5%", "firefox"])
        self.assertEqual(out[2].split(), ["21", "alice", "12.0%", "Web", "Content"])
        self.assertEqual(out[3].split(), ["1", "root", "0.1%", "bash"])

    def test_zombies_are_listed_and_none_is_reported_clearly(self):
        sb = Sandbox(self)
        sb.fake("ps", "cat <<'EOF'\n  PID  PPID STAT COMMAND\n    1     0 Ss   init\n  50     1 Z    defunct-thing\n  51     1 S+   bash\nEOF\n")
        out = sb.run(cmd("zombie-processes")).stdout.splitlines()
        self.assertEqual(out[0].split(), ["PID", "PPID", "STAT", "COMMAND"])
        self.assertEqual(out[1].split(), ["50", "1", "Z", "defunct-thing"])
        self.assertEqual(len(out), 2)
        sb.fake("ps", "cat <<'EOF'\n  PID  PPID STAT COMMAND\n    1     0 Ss   init\nEOF\n")
        self.assertEqual(sb.run(cmd("zombie-processes")).stdout.strip(), "No zombie processes - good")

    def test_process_tree_stops_at_40_lines(self):
        sb = Sandbox(self)
        sb.fake("ps", "i=0; while [ $i -lt 100 ]; do echo \"line $i\"; i=$((i+1)); done\n")
        out = sb.run(cmd("process-tree")).stdout.splitlines()
        self.assertEqual((len(out), out[-1]), (40, "line 39"))


class SecurityTests(unittest.TestCase):
    def test_login_users_lists_only_real_login_shells(self):
        sb = Sandbox(self)
        passwd = sb.file("passwd", "root:x:0:0:root:/root:/bin/bash\ndaemon:x:1:1::/:/usr/sbin/nologin\n"
                                   "nobody:x:65534:65534::/:/bin/false\nalice:x:1000:1000::/home/alice:/bin/zsh\nsvc:x:999:999:::\n")
        out = sb.run(cmd("login-users").replace("/etc/passwd", passwd)).stdout.splitlines()
        self.assertEqual([l.split()[0] for l in out], ["root", "alice", "svc"])
        self.assertEqual(out[1].split(), ["alice", "/bin/zsh"])

    def test_login_users_really_runs_here(self):
        result = subprocess.run(["sh", "-c", cmd("login-users")], stdout=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("root", result.stdout)

    def test_empty_passwords(self):
        sb = Sandbox(self)
        shadow = sb.file("shadow", "root:$6$abc:19000:0:99999:7:::\nbob::19000:0:99999:7:::\ndaemon:*:19000:0:99999:7:::\ncarol::19000::::::\n")
        self.assertEqual(sb.run(cmd("empty-passwords").replace("/etc/shadow", shadow)).stdout.splitlines(), ["bob", "carol"])
        clean = sb.file("clean", "root:$6$abc:19000:0:99999:7:::\ndaemon:!:19000:0:99999:7:::\n")
        self.assertEqual(sb.run(cmd("empty-passwords").replace("/etc/shadow", clean)).stdout.strip(), "None found - good")

    def test_docker_group_works_whether_or_not_the_group_exists(self):
        result = subprocess.run(["sh", "-c", cmd("docker-group")], stdout=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.strip())
        sb = Sandbox(self)
        sb.fake("getent", 'echo "docker:x:999:alice,bob"\n')
        self.assertEqual(sb.run(cmd("docker-group")).stdout.strip(), "docker:x:999:alice,bob")
        sb.fake("getent", "exit 2\n")
        self.assertEqual(sb.run(cmd("docker-group")).stdout.strip(), "No docker group on this system")

    def test_ssh_settings_shows_only_the_key_ones(self):
        sb = Sandbox(self)
        sb.fake("sshd", "printf 'port 22\\npermitrootlogin no\\nloglevel INFO\\npasswordauthentication yes\\n"
                        "subsystem sftp /usr/lib/sftp-server\\nmaxauthtries 6\\npermitemptypasswords no\\n'\n")
        out = sb.run(cmd("ssh-settings")).stdout.splitlines()
        self.assertEqual(out, ["port 22", "permitrootlogin no", "passwordauthentication yes", "maxauthtries 6"])

    def test_ssh_settings_without_an_ssh_server(self):
        sb = Sandbox(self)
        result = sb.run(cmd("ssh-settings"), empty_path=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "sshd (the SSH server) is not installed"))

    def test_firewall_status_picks_the_first_tool_it_finds(self):
        sb = Sandbox(self)
        sb.fake("iptables", 'echo "iptables $*"\n')
        self.assertEqual(sb.run(cmd("firewall-status"), only_fakes=True).stdout.strip(), "iptables -S")
        sb.fake("nft", 'echo "nft $*"\n')
        self.assertEqual(sb.run(cmd("firewall-status"), only_fakes=True).stdout.strip(), "nft list ruleset")
        sb.fake("ufw", 'echo "ufw $*"\n')
        self.assertEqual(sb.run(cmd("firewall-status"), only_fakes=True).stdout.strip(), "ufw status verbose")

    def test_firewall_status_with_no_tool(self):
        sb = Sandbox(self)
        result = sb.run(cmd("firewall-status"), empty_path=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "No firewall tool found (ufw, nft or iptables)"))

    def test_failed_logins(self):
        sb = Sandbox(self)
        sb.fake("lastb", 'echo "root     ssh:notty    1.2.3.4   Mon Dec  1 10:00 - 10:00  (00:00)"\n')
        self.assertIn("1.2.3.4", sb.run(cmd("failed-logins")).stdout)
        sb.fake("lastb", 'echo "lastb: cannot open /var/log/btmp" >&2; exit 1\n')
        result = sb.run(cmd("failed-logins"))
        self.assertEqual(result.returncode, 0)  # no record is information, not a failure
        self.assertIn("No failed-login record found", result.stdout)

    def test_suid_and_world_writable_find_the_right_files(self):
        sb = Sandbox(self)
        tree = os.path.join(sb.root, "tree")
        os.mkdir(tree)
        for name, mode in (("suidprog", 0o4755), ("plain", 0o644), ("open", 0o666), ("script", 0o755)):
            path = os.path.join(tree, name)
            open(path, "w").close()
            os.chmod(path, mode)
        suid = sb.run(cmd("suid-files").replace("find /", "find " + tree, 1))
        self.assertEqual(suid.stdout.splitlines(), [os.path.join(tree, "suidprog")])
        writable = sb.run(cmd("world-writable-files").replace("find /", "find " + tree, 1))
        self.assertEqual(writable.stdout.splitlines(), [os.path.join(tree, "open")])
        self.assertEqual((suid.returncode, writable.returncode), (0, 0))

    def test_world_writable_says_so_when_there_are_none(self):
        sb = Sandbox(self)
        tree = os.path.join(sb.root, "quiet")
        os.mkdir(tree)
        open(os.path.join(tree, "plain"), "w").close()
        result = sb.run(cmd("world-writable-files").replace("find /", "find " + tree, 1))
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "None found - good"))


if __name__ == "__main__":
    unittest.main()
