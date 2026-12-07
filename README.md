# claude-manage

`cc-sessions`: a terminal menu to start, resume, rename and delete Claude Code
sessions of **all** projects, listed by name instead of id.

```
Claude Code sessions (6)
  new      New session
  resume   Resume a session
  delete   Delete sessions
  rename   Rename a session
  quit     Quit
```

- **new**: pick a directory (the current one, a project that already has
  sessions, or any other) and start Claude Code there.
- **resume**: runs `claude --resume <id>` in the session's project directory.
  If the session is open elsewhere, it offers to close it there first
  (SIGTERM, then SIGKILL after asking) and opens it here.
- **rename**: writes the same `custom-title` record as `/rename`.
- **delete**: removes the transcript and the session's data in
  `file-history/`, `session-env/` and `tasks/`.

Claude Code runs as a child process: when you exit it you are back in the
menu. Open sessions are marked `RUN`; they are never renamed or deleted.

Session names: the `/rename` title, else Claude Code's automatic title, else
the first prompt.

## Install

Needs Linux (`/proc`), Python 3.9+ and `whiptail` (`apt install whiptail`).

```sh
pipx install --editable ~/programs/claude-manage   # puts cc-sessions in ~/.local/bin
```

## Usage

```sh
cc-sessions                 # menu
cc-sessions -n              # dry run: show what would happen, change nothing
cc-sessions --claude-dir D  # use another data directory than ~/.claude
python -m claude_manage     # same, without installing
```

## Layout

| Module | Role |
|---|---|
| `store.py` | reads sessions from `~/.claude/projects/*/*.jsonl`; rename, delete |
| `procs.py` | finds running Claude Code processes (`~/.claude/sessions/*.json` + `/proc`), stops them |
| `ui.py` | whiptail dialogs |
| `app.py` | the menu and its actions |
| `cli.py` | `cc-sessions` entry point |

## Tests

```sh
python -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

The tests use a throwaway data directory and a scripted UI; they never touch
`~/.claude`.
