# tacman JSON Interface (schema 1) - DRAFT

memory-tracker
**Implementation status (engine 0.5.0):** everything in this document is
implemented and tested: `info`, `list`, `plan`, `run` (including `--dry-run`) and
the `custom add/edit/delete` commands.

`tacman menu` is an interactive front-end that uses only this interface, so it
doubles as a reference client. `info` and `list` accept `--pretty` for indented
memory-tracker
output meant for humans. `tacman --version` prints `tacman 0.5.0` as plain text (the
one exception to "JSON only"); programs should read `engine_version` from `info`.

The menu also keeps `sudo` unlocked while it is open, and `run --keep-sudo` does the
same for one queue; see "Sudo and your password" below.

The menu shows a banner and colors only in a real terminal (`NO_COLOR=1` or
`tacman menu --no-color` turn the colors off; `TACMAN_THEME=neon|matrix|sunset` picks
the banner colors). The JSON commands never print colors or a banner.

tacman is a Python engine. Front-ends and tools written in any language use it by
running the `tacman` command with `--json` and reading what it prints. This file
is the team agreement: if the engine and this document disagree, fix one of them
right away.

## 1. Ground rules

- **stdout carries JSON only.** Human-readable messages and debug logs go to stderr.
- **UTF-8** everywhere.
- **Every response has `"schema": 1`.** Breaking changes bump this number. Adding
  new fields is not breaking, so clients must **ignore fields they don't know**.
- **Refer to entries by `id`, never by position.** Menu order can change; ids don't.
- The engine never prompts. It is non-interactive: stdin is closed for jobs, and
  anything a command needs (like a package name) is passed in as a parameter.

## 1a. Supported platforms (v1)

The first release targets two families only:

| Family | Package manager | Covers (via `ID` / `ID_LIKE`) |
|--------|-----------------|-------------------------------|
| Debian | `apt` | Debian, Ubuntu, Linux Mint, Pop!_OS, Raspberry Pi OS, Kali |
| Arch | `pacman` | Arch, Manjaro, EndeavourOS |

- Detection checks `ID` first, then each word in `ID_LIKE`, and finally which
  package manager binary exists.
- On any other distro the engine still starts: `info` reports
  `"supported": false`, and `list` returns only universal entries (those with a
  single `command`, such as `df -h`). Package-specific entries stay hidden.
- Dnf, zypper and apk are planned for a later release. The catalog format already
  allows their keys, so adding them later changes no front-end.

## 2. Response shapes

Most commands print a single JSON object and exit.

Success:

```json
{ "schema": 1, "ok": true, "data": { } }
```

Failure:

```json
{ "schema": 1, "ok": false, "error": { "code": "unknown_id", "message": "No entry with id 'disk-usagee'" } }
```

`code` is for programs, `message` is for humans.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Unexpected engine error |
| 2 | Bad usage / invalid arguments |
| 3 | Unknown entry id |
| 4 | Confirmation required (risky entries not approved) |
| 5 | A job in the queue failed (for `run`) |
| 130 | `run` was interrupted (Ctrl-C) |

## 3. The entry object

```json
{
  "id": "update-system",
  "name": "Update system",
  "description": "refresh + upgrade all packages",
  "category": "Packages",
  "command": "apt update && apt upgrade -y",
  "sudo": true,
  "risky": false,
  "params": [],
  "source": "builtin"
}
```

| Field | Type | Notes |
|-------|------|-------|
| `id` | string | Stable, lowercase, `a-z0-9-`. Unique. |
| `name` | string | Display name. |
| `description` | string | One line. |
| `category` | string | Free text; builtin ones: System info, Packages, Disk, Network, Users, Services, Misc. |
| `command` | string | Already resolved for this machine. Always run via `sh -c`, so catalog commands must be plain POSIX shell. |
| `sudo` | bool | Engine runs it with `sudo -n`. |
| `risky` | bool | Needs explicit confirmation before it runs. |
| `params` | array | Inputs the entry needs, see below. Empty if none. |
| `source` | string | `"builtin"` or `"custom"`. Only custom entries can be edited or deleted. |

### Params

Entries that used to prompt (install package, DNS lookup...) declare what they need:

```json
"params": [ { "name": "package", "prompt": "package name", "required": true } ]
```

In the catalog, the command uses a placeholder such as `apt install -y {package}`.
The engine shell-quotes the value before substituting it, so a value like
`nginx; rm -rf ~` cannot inject extra commands. Front-ends ask the user and pass
values with `--param package=nginx`. If one queue has two entries that need the
same param name (install and remove both want `package`), use the namespaced form
`--param install-package.package=nginx`, which wins over the plain form.

**Values must not start with `-`.** Quoting stops a value from running extra shell
commands, but a value like `--force` would still be read as an *option* by the
program it is passed to (`apt install -y --force`). No real package, service or host
name starts with a dash, so `run` and `plan` refuse such a value with the error
`invalid_param` (exit code 2; `details.params` lists the offending `id` and `name`).
Nothing runs. A dash anywhere else in the value (`lib32-gcc-libs`) is fine. A missing
param is reported before an invalid one. Front-ends should check this while the user
types; the menu does.

## 4. Commands

### `tacman info --json`

```json
{ "schema": 1, "ok": true, "data": {
 memory-tracker
    "engine_version": "0.5.0",

    "distro_id": "ubuntu",
    "distro_name": "Ubuntu",
    "id_like": ["debian"],
    "pkg_manager": "apt",
    "family": "debian",
    "supported": true,
    "is_root": false,
    "sudo_cached": false
} }
```

`family` is `"debian"`, `"arch"`, or `null` on an unsupported distro. `pkg_manager`
is `null` when none is found. `sudo_cached` is true when privileged jobs can run right now without a
password (already root, or sudo credentials are cached). If it is false and the
queue has `sudo` entries, the front-end should ask the user to run `sudo -v`.
When the engine itself runs as root it skips the `sudo` prefix entirely.

### `tacman list --json [--category NAME] [--search WORD]`

Returns only entries that work on this machine.

```json
{ "schema": 1, "ok": true, "data": { "entries": [ { "...": "entry object" } ] } }
```

### `tacman plan --json <id> [<id> ...] [--param name=value]`

Dry run. Shows exactly what would execute, in order, and changes nothing.

```json
{ "schema": 1, "ok": true, "data": {
    "jobs": [
      { "id": "disk-usage", "command": "df -h", "argv": ["sh", "-c", "df -h"], "sudo": false, "risky": false },
      { "id": "restart-networking", "command": "systemctl restart NetworkManager", "argv": ["sudo", "-n", "sh", "-c", "systemctl restart NetworkManager"], "sudo": true, "risky": true }
    ],
    "needs_confirmation": ["restart-networking"],
    "missing_params": []
} }
```

- There is one job per id given, in the same order (an id listed twice appears twice).
- `needs_confirmation` lists each risky id once; these are the ids `run` would
  refuse without `--confirm-risky`.
- Missing params are **reported, not an error**, so a front-end can ask for them:
  `"missing_params": [{"id": "install-package", "name": "package"}]`. The affected
  job still appears, with its `{package}` placeholder unfilled in `command`.
- An unknown id is an error (`unknown_id`, exit code 3), as with `run`.
- A param value starting with `-` is an error (`invalid_param`, exit code 2), as with
  `run`: see "Params" in section 3.
- `argv` is exactly what `run` would execute. For `sudo` entries it starts with
  `["sudo", "-n"]`, unless the engine itself runs as root.

### `tacman run --json <id> [<id> ...] [options]`

Runs the ids **in the order given**, one at a time. Unlike other commands this one
**streams JSON Lines**: one JSON object per line, flushed immediately.

Options:

- `--param name=value` (repeatable) fills entry params.
- `--confirm-risky id1,id2` approves specific risky entries (or `all`).
- `--on-failure continue|abort` (default `abort`).
- `--dry-run` behaves like `plan` but in event form.
- `--keep-sudo` renews sudo's password timer in the background while the queue runs,
  so a long queue can't outlast it. It is used only if a job needs `sudo` and the engine
  is not root, and it is ignored with `--dry-run`. Cache the password first (`sudo -v`);
  the engine never asks for it and never sees it. It is best effort: if the timer can't
  be renewed, later `sudo` jobs fail with `sudo_password_required` as usual.

Before anything runs, the engine validates the whole queue. If a risky id isn't
approved it exits with code 4 and runs nothing. If an id is unknown, code 3. If a
required param is missing, code 2.

#### Events

Every line has `"schema": 1`, an `"event"` name, and a `"ts"` (ISO 8601 UTC).

```json
{"schema":1,"event":"queue_start","ts":"...","total":2,"ids":["disk-usage","uptime-load"],"dry_run":false}
{"schema":1,"event":"job_start","ts":"...","index":1,"total":2,"id":"disk-usage","name":"Disk usage","command":"df -h","argv":["sh","-c","df -h"]}
{"schema":1,"event":"output","ts":"...","id":"disk-usage","stream":"stdout","text":"Filesystem  Size  Used ..."}
{"schema":1,"event":"job_end","ts":"...","id":"disk-usage","status":"ok","exit_code":0,"duration_ms":41}
{"schema":1,"event":"queue_end","ts":"...","ok":true,"completed":2,"failed":0,"skipped":0}
```

- `output.stream` is `"stdout"` or `"stderr"`. Each event is one line of output
  without its trailing newline.
- `job_end.status` is one of `ok`, `failed`, `skipped`.
- `job_start` includes the final `command` (params filled in) and the exact `argv`.
- A failed job includes `exit_code` and may include `reason`, for example
  `"sudo_password_required"` (front-end should have asked for `sudo -v` first).
- With `--on-failure abort`, remaining jobs get a `job_end` with `status: "skipped"`
  and `"reason": "aborted"` (no `job_start` for them), then `queue_end` follows.
  If the user interrupts, the running job ends with `reason: "interrupted"` and the
  rest are skipped with the same reason.
- With `--dry-run`, every job emits `job_start` then `job_end` with
  `status: "skipped"`, `reason: "dry_run"`; nothing executes and no confirmation is needed.
- The process exit code is 0 if every job is ok, otherwise 5.

### Custom entries

All three print a normal single-object response (section 2).

```
tacman custom add --json --name "Docker containers" --command "docker ps" \
    [--description TEXT] [--category NAME] [--id ID] [--sudo] [--risky]
tacman custom edit --json <id> [--name TEXT] [--description TEXT] [--category NAME] \
    [--command TEXT] [--sudo | --no-sudo] [--risky | --no-risky]
tacman custom delete --json <id>
```

- **add** needs `--name` and `--command`; the category defaults to `Custom`. It
  returns the new entry (section 3) with its generated `id`: the name in lowercase
  with dashes (`Docker containers` becomes `docker-containers`), plus `-2`, `-3`...
  if that id is taken. `--id` lets you choose the id instead; a taken id is an error
  (`invalid_entry`). Tip: write `--command=-x ...` (with the `=`) when a value starts
  with a dash.
- **edit** changes only the fields you give (at least one is required) and never
  changes the `id`. A new `--command` replaces any per-package-manager `commands` of a
  hand-written entry. Fields the command doesn't know about, such as hand-written
  `params`, are kept.
- **delete** returns `{ "id": "...", "name": "...", "deleted": true }`.
- Entries made with these commands have one universal command and no params.
  Hand-written entries in the catalog file can use `commands` and `params` (section 6).
- Builtin entries can't be edited or deleted: `builtin_readonly`.
- The file is `~/.config/tacman/catalog.json` (override with `$TACMAN_CATALOG`) and
  is written atomically. If it is damaged (not valid JSON, or not an array), these
  commands fail with `catalog_unreadable` and leave it **untouched**, so it can be
  repaired by hand. `list` and `run` just skip a damaged file with a warning.
- The interactive menu uses these commands: type `add` to add your own command, or
  `delete` to remove one of yours.

## 5. Error codes (`error.code`)

`unknown_id`, `missing_param`, `invalid_param`, `confirmation_required`,
`builtin_readonly`, `invalid_entry`, `catalog_unreadable`, `usage`, `internal`.

| `error.code` | Exit code |
|--------------|-----------|
| `unknown_id` | 3 |
| `confirmation_required` | 4 |
| `catalog_unreadable`, `internal` | 1 |
| `usage`, `missing_param`, `invalid_param`, `builtin_readonly`, `invalid_entry` | 2 |

(Exit codes 5 and 130 come from `run` itself and have no error object.)

## Sudo and your password

Tacman never sees, asks for or stores your sudo password. `sudo` asks you directly,
once (`sudo -v`), and the engine's jobs run with `sudo -n`, which can never prompt.

To stop sudo's timer running out mid-queue there is an opt-in keep-alive: while it is
on, a background thread runs `sudo -n -v` every 30 seconds. That only extends the timer
sudo already created. It cannot create one, it runs nothing else, and it gives up
quietly the first time a renewal fails. It stops when the menu is closed, or when the
`run` that started it ends.

- **Menu:** when a queue needs `sudo`, it offers to ask sudo for the password and keep
  it unlocked until you quit (asked once per session).
- **Other front-ends:** run `sudo -v` in the terminal, then use `run --keep-sudo`.
- **Trade-off:** while sudo is unlocked, other programs running as you in the same
  terminal can use it without a password. That is how sudo's timer always works; the
  keep-alive only makes the window last longer.

## 6. Catalog file format (for people adding entries)

Catalog files are JSON arrays. An entry gives either one universal `command`, or a
`commands` object keyed by package manager. v1 supports `apt` and `pacman`;
`dnf`, `zypper` and `apk` are planned. Entries with no variant for the current
machine are hidden.

```json
[
  { "id": "disk-usage", "name": "Disk usage", "description": "filesystem space",
    "category": "Disk", "command": "df -h" },
  { "id": "update-system", "name": "Update system", "description": "refresh + upgrade all packages",
    "category": "Packages", "sudo": true,
    "commands": { "apt": "apt update && apt upgrade -y", "pacman": "pacman -Syu --noconfirm" } }
]
```

Builtin package-specific entries must provide both `apt` and `pacman` variants (a
test enforces this). A custom entry may provide just one, for example a command
that only exists on Arch; it is simply hidden on the other family.

## 7. Who owns what

| Area | Owner |
|------|-------|
| Engine (detection, catalog, queue, safety, this contract) | Obby |
| Front-end(s) | _TBD_ |
| Catalog entries / categories | _TBD_ |
| Tests and docs | _TBD_ |

## 8. Open decisions (settle these as a group)

1. Do we add a `tacman serve` mode (long-running, JSON over stdin/stdout) so a UI
   doesn't pay startup cost per call?
2. ~~`sh` or `bash`?~~ **Decided: `sh -c`.** Builtin entries are POSIX shell only; avoid
   bash-isms such as `read -p` in catalog commands (dash on Debian lacks them).
3. Do we want a run log file (`~/.local/state/tacman/runs.jsonl`)?
4. Minimum supported Python version (suggest 3.8).
