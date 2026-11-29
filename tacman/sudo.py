"""Keep sudo unlocked while Tacman is busy.

sudo remembers your password for a few minutes after you type it, and the
engine's jobs use `sudo -n` (never prompts). A long queue, or a menu left open
while you read something, can outlast that window. SudoKeepAlive renews sudo's
own timer in the background with `sudo -n -v`.

What it does NOT do: it never sees, asks for, or stores your password. You still
type that yourself, to sudo, once. It only extends the timer sudo already
created, it can't create one, and when a renewal fails (the timer ran out, or
sudo says no) it stops quietly. The `-n` flag means sudo can never prompt from
this background thread.
"""
from __future__ import annotations

import subprocess
import threading
from typing import Callable, List, Optional

RENEW_COMMAND = ["sudo", "-n", "-v"]  # -n: never prompt. -v: refresh the timer, run nothing.
DEFAULT_INTERVAL = 30.0  # seconds; short enough for sudo timeouts of 1 minute or more


class SudoKeepAlive:
    def __init__(self, interval: float = DEFAULT_INTERVAL, run: Callable = subprocess.run):
        self.interval = interval
        self._run = run
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.failed = False     # True once a renewal failed and the keep-alive gave up
        self.declined = False   # for front-ends: the user said no, so don't ask again

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Begin renewing. Does nothing if it is already running."""
        if self.active:
            return
        self._stop.clear()
        self.failed = False
        self._thread = threading.Thread(target=self._loop, name="tacman-sudo-keepalive", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop renewing. The timer then runs out by itself, as usual."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def _renew(self) -> bool:
        try:
            result = self._run(RENEW_COMMAND, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10)
            return result.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            if not self._renew():
                self.failed = True
                return

    def __enter__(self) -> "SudoKeepAlive":
        self.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.stop()
