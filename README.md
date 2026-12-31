# tacman

[![tests](https://github.com/obby-nyemba/tacman/actions/workflows/tests.yml/badge.svg)](https://github.com/obby-nyemba/tacman/actions/workflows/tests.yml)

Pick Linux commands from a menu instead of typing them. Python engine with a
JSON interface, built for Debian and Arch.

Tacman has a catalog of about 50 everyday admin commands (system info, packages,
disk, network, users, services, memory, processes, security). It detects your distro, shows only the commands
that work on it, lets you pick several, and runs them one at a time with live
output. Risky commands need an explicit yes.

**Works on:** the Debian family (apt: Debian, Ubuntu, Mint, Pop!_OS, Kali) and the
Arch family (pacman: Arch, Manjaro, EndeavourOS). On any other distro it still
starts, but only shows the commands that work everywhere.

**Needs:** Python 3.8 or newer. Nothing to install: it uses only the standard library.

## Quick start

```
git clone https://github.com/obby-nyemba/tacman.git
cd tacman
python3 -m tacman
```

That opens the menu, under a colored TACMAN banner. Below the banner it looks like this
(trimmed):

```
[ SYSTEM ]
────────────────────────────────────────────
Distro          : Arch Linux (arch)
Package manager : pacman
Commands        : 49 available
sudo            : locked - will ask when needed

== System info ==
    1. Kernel & hostname                         uname -a
    2. Memory usage                              RAM usage summary
    ...

== Packages ==
    7. Update system              [sudo]         refresh + upgrade all packages
    8. Install package            [sudo]         install a package by name
    9. Remove package             [sudo] [RISKY] remove a package by name
    ...
```

![The Tacman menu on Arch Linux](docs/images/menu.png)

Type numbers, ranges or a keyword, separated by spaces: `1 4 6-8`, or `disk`, then
press Enter. Tacman runs your picks one at a time, in the order you typed them. It asks
first for anything a command needs, like a package name, and if one fails you choose
whether to continue or stop. Add a `?` at the end (`1 4 6-8 ?`) to look over the queue
first: there `move 2 1` and `del 3` reorder or remove jobs, and `run` starts it. Type
`add` to add a command of your own, `delete` to remove one of yours, and `q` to quit.

![Picking two commands and running them](docs/images/run.png)

In a terminal the menu uses color: red for risky commands, yellow for ones that need
sudo, green for success. Set `NO_COLOR=1` or run `python3 -m tacman menu --no-color` to
turn the colors off, or `TACMAN_THEME=matrix` (or `sunset`) to change the banner colors.
Scripts and the JSON commands never get colors.

To get a `tacman` command instead of `python3 -m tacman`, run `pip install .` inside
a virtual environment, or `pipx install .`

## Using it from scripts

Everything except the menu prints JSON, so any language can use it. Add `--pretty` to
`info` and `list` to make the output readable.

Look around:

```
python3 -m tacman info --pretty            # your distro and package manager
python3 -m tacman list --category Disk     # what is available (also: --search word)
python3 -m tacman --version
```

Preview before running (nothing is changed):

```
python3 -m tacman plan install-package --param package=htop
python3 -m tacman run install-package --param package=htop --dry-run
```

Run:

```
python3 -m tacman run disk-usage uptime-load
python3 -m tacman run update-system --keep-sudo     # long run: keep sudo unlocked
```

**Risky commands** (like `restart-networking` or `remove-package`) are refused unless
you confirm them with `--confirm-risky <id>`. Confirming really runs them, so only do
it when you mean to.

**Parameters:** entries that need input take `--param name=value`. Values are
shell-quoted, and values that start with `-` are refused so they can't be mistaken
for options.

**Your own commands:**

```
python3 -m tacman custom add --name "Long listing" --command "ls -la"
python3 -m tacman custom delete long-listing
```

They are stored in `~/.config/tacman/catalog.json`.

## Sudo and your password

Some commands need sudo. Tacman never sees, asks for or stores your password: sudo asks
you directly, once. In the menu, Tacman then offers to keep sudo unlocked while the menu
is open (it renews sudo's own timer every 30 seconds with `sudo -n -v`, which can't
prompt), so a long queue can't run out of time. Quit the menu and it stops. In scripts,
run `sudo -v` first and add `--keep-sudo` to `run`.

While sudo is unlocked, other programs running as you in the same terminal can use it
without a password too. That is how sudo's timer always works; keeping it alive just
makes the window longer.

## For developers

The engine's JSON interface is documented in [INTERFACE.md](INTERFACE.md). Front-ends
in any language are built on it, and the menu is a working example. The same file
describes the catalog format (section 6) if you want to add commands.

- `tacman/detect.py`: distro and package manager
- `tacman/catalog.py`: built-in and custom entries
- `tacman/runner.py`: the run queue, parameters, the sudo prefix
- `tacman/sudo.py`: the sudo keep-alive
- `tacman/cli.py`: the commands and their JSON output
- `tacman/menu.py`: the interactive menu
- `tacman/data/builtin.json`: the catalog
- `tests/`: run them with `python3 -m unittest discover`

GitHub runs the tests on every pull request, on Debian, Arch and Python 3.8, 3.10
and 3.12. To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT, see [LICENSE](LICENSE).
