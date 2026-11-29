# tacman

[![tests](https://github.com/obby-nyemba/tacman/actions/workflows/tests.yml/badge.svg)](https://github.com/obby-nyemba/tacman/actions/workflows/tests.yml)

Pick Linux commands from a menu instead of typing them. Python engine with a
JSON interface, built for Debian and Arch.

A curated command catalog plus a sequential run queue. The Python engine is the
core; front-ends in any language talk to it through the contract in
[INTERFACE.md](INTERFACE.md).

Targets Debian-family (apt) and Arch-family (pacman) systems. Python 3.8+,
standard library only.

```
python3 -m tacman menu     # interactive menu (same as just: python3 -m tacman)
python3 -m tacman info
python3 -m tacman list [--category Disk] [--search word]
python3 -m tacman run disk-usage uptime-load
python3 -m tacman run install-package --param package=htop --dry-run
python3 -m tacman --version
python3 -m tacman run update-system --keep-sudo   # renew sudo's timer during a long run
python3 -m tacman plan install-package --param package=htop     # show what would run
python3 -m tacman custom add --name "Long listing" --command "ls -la"
python3 -m tacman run restart-networking --confirm-risky restart-networking
```

Run the tests: `python3 -m unittest discover`

Layout: `tacman/detect.py` (distro + package manager), `tacman/catalog.py`
(builtin + custom entries), `tacman/runner.py` (queue, params, sudo),
`tacman/cli.py` (commands + JSON output),
`tacman/menu.py` (interactive menu), `tacman/data/builtin.json` (the catalog).
Custom entries: `~/.config/tacman/catalog.json`, same format as `builtin.json`. Add
them from the menu (type `add`) or with `tacman custom add`.

## Sudo and your password

Some commands need sudo. Tacman never sees, asks for or stores your password: sudo asks
you directly, once. In the menu, Tacman then offers to keep sudo unlocked while the menu
is open (it renews sudo's own timer every 30 seconds with `sudo -n -v`, which can't
prompt), so a long queue can't run out of time. Quit the menu and it stops. In scripts,
run `sudo -v` first and add `--keep-sudo` to `run`.

While sudo is unlocked, other programs running as you in the same terminal can use it
without a password too. That is how sudo's timer always works; keeping it alive just
makes the window longer.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT, see [LICENSE](LICENSE).
