# claude-manage

`cm`: a terminal menu to start, continue, resume, rename, move and delete Claude Code
sessions of **all** projects, listed by name instead of id.

```
Claude Code sessions (6)
  new      New session
  continue Continue: <last session's name>
  resume   Resume a session
  delete   Delete sessions
  rename   Rename a session
  move     Move a session's location
  quit     Quit
```

- **new**: pick a directory (the current one, a project that already has
  sessions, or any other) and start Claude Code there.
- **continue**: resumes the most recently used session that isn't open
  elsewhere, named in the menu (like `claude --continue`, but across all
  projects).
- **resume**: runs `claude --resume <id>` in the session's project directory.
  If the session is open elsewhere, it offers to close it there first
  (SIGTERM, then SIGKILL after asking) and opens it here.
- **rename**: writes the same `custom-title` record as `/rename`.
- **move**: moves the session to another project directory, so it resumes
  from there. The transcript goes to that directory's project folder and the
  recorded `cwd` that was the old directory becomes the new one; nothing else
  in the conversation changes.
- **delete**: removes the transcript and the session's data in
  `file-history/`, `session-env/` and `tasks/`.

Claude Code runs as a child process: when you exit it you are back in the
menu. Open sessions are marked `RUN`; they are never renamed, moved or deleted.
The menu and the Claude Code sessions started from it share one alternate
screen: starting or leaving a session goes straight between them, and your
shell's screen is never shown in between or written to. Quitting `cm` shows
it as it was. (Claude Code's own output goes through `cm` for this; its
keyboard input doesn't. Its "Resume this session with..." on exit isn't
shown: `cm` resumes sessions anyway.)

Keys: arrows, or vim keys in lists and buttons: `j`/`k` down/up, `g`/`G`
first/last, `Ctrl-D`/`Ctrl-U` (or `Ctrl-F`/`Ctrl-B`) page down/up, `h`/`l`
between buttons. Text fields take every key as typed. Space ticks an item in
the delete list, Enter confirms, Esc or `q` goes back (out of the main menu:
quits), Ctrl-C quits.

Resizing the terminal redraws the open dialog at the new size (whiptail
can't resize a dialog itself, so it is reopened; a highlight, checked items
or typed text in it start over).

Session names: the `/rename` title, else Claude Code's automatic title, else
the first prompt.

## Install

Needs Linux (`/proc`), Python 3.9+ and `whiptail` (`apt install whiptail`).
`figlet` (`apt install figlet`) is optional: with it, the main menu shows a
"Claude Manage" banner.

```sh
pipx install --editable ~/programs/claude-manage   # puts cm in ~/.local/bin
```

## Usage

```sh
cm                 # menu
cm -n              # dry run: show what would happen, change nothing
cm --claude-dir D  # use another data directory than ~/.claude
python -m claude_manage  # same, without installing
```

## Configuration

`~/.config/claude-manage/config` (or `$XDG_CONFIG_HOME/claude-manage/config`):

```ini
# figlet font of the banner: a name or a path to a .flf file
font = ANSI Shadow
```

A font name is looked up as `<name>.flf` in `~/.config/claude-manage/fonts/`,
then `~/.config/claude-manage/`, then the fonts bundled with claude-manage
(ANSI Shadow and the smaller Calvin S, from [xero/figlet-fonts](https://github.com/xero/figlet-fonts)),
then figlet's own font directory (`figlet -I2`). The banner is left out when
figlet or the font is missing, or when the terminal is too small for it.

### Colors

```ini
palette = claude                    # dark, claude, or your own
color.title = #ffffff,#1e1e1e       # optional: change single elements on top
```

Without `palette` or `color.` lines whiptail keeps its own colors (and
`$NEWT_COLORS`). `dark` is neutral grays, `claude` is `dark` with Claude's
orange `#d97757`.

**Your own palette**: a file `~/.config/claude-manage/palettes/NAME.conf`,
used with `palette = NAME`:

```ini
# ocean: blue accents
base = dark                         # optional: start from another palette
title         = #5fafff,#1e1e1e
border        = #00afff,#1e1e1e
actsellistbox = #000000,#5fafff
```

Each line is `element = #foreground,#background`, in hex (`#rrggbb` or
`#rgb`). Elements that neither the palette nor its base set are taken from
the bundled `dark`, which sets them all, so every color on screen is one you
chose and none comes from the terminal's theme. A palette with the name of a
bundled one replaces it; to start from a bundled palette, copy it from
`src/claude_manage/palettes/`.

Hex colors need a terminal with 24-bit color; `cm` tells whiptail it has
one (`COLORTERM=truecolor`). Under tmux, its `terminal-features` (or
`terminal-overrides`) must include `RGB` for your outer terminal.

Elements:

| Element | Colors |
|---|---|
| `root` | screen background |
| `window`, `border`, `shadow`, `title` | the dialog box |
| `textbox` | banner and prompt text |
| `sellistbox` / `actsellistbox` | menu items / the highlighted one |
| `checkbox` / `actcheckbox` | delete list items / the highlighted one |
| `entry`, `disentry` | text fields |
| `compactbutton` | `<Ok>` `<Cancel>` |
| `listbox`, `actlistbox`, `button`, `actbutton`, `label`, `acttextbox`, `roottext`, `helpline`, `emptyscale`, `fullscale` | other newt widgets |

**Claude Code follows the palette.** Sessions started from `cm` use a Claude
Code theme made from it: `cm` writes `~/.claude/themes/cm-<palette>.json` and
starts `claude --settings '{"theme": "custom:cm-<palette>"}'`. Plain `claude`
and the `theme` in your Claude settings are left alone. The theme takes its
colors from the palette:

| Claude Code | palette |
|---|---|
| `claude` (accent), `permission`, `suggestion` | `actlistbox` background |
| `inverseText` | `actlistbox` foreground |
| `promptBorder`, `bashBorder` | `border` foreground |
| `text` | `window` foreground |
| `inactive`, `subtle` | `disentry` foreground |
| `userMessageBackground` | `entry` background |
| `selectionBg` | its own `claude.selectionBg` line (bundled palettes set one) |

and the base is `dark` or `light` after the `root` background. Anything else
(success, error, warning, diffs, ...) keeps Claude Code's own color unless a
`claude.TOKEN = #color` line sets it, in a palette or in the config:

```
claude.success = #a3be8c
claude.diffAdded = #3d4f42
```

Token names are Claude Code's
([list](https://code.claude.com/docs/en/terminal-config.md#create-a-custom-theme)).
A Claude Code theme has no screen background: Claude Code draws on the
terminal's. So while a session started from `cm` runs, `cm` sets the
terminal's own text and background colors to the palette's `window` colors
(escape sequences OSC 10/11; tmux 3.3+ applies them to the pane) and resets
them to the terminal's defaults when it exits (OSC 110/111).
Inside tmux Claude Code rounds colors to the 256-color palette, so a hex
color comes out as its nearest neighbor (#5e81ac as a cyan); when
`COLORTERM` is `truecolor` or `24bit`, `cm` starts Claude with
`CLAUDE_CODE_TMUX_TRUECOLOR=1` (unless already set) so it keeps exact colors.
`claude_theme = no` in the config turns all of this off.

A typo in a palette or element name, or a color that isn't hex, stops `cm`
with an error naming it.

## Layout

| Module | Role |
|---|---|
| `store.py` | reads sessions from `~/.claude/projects/*/*.jsonl`; rename, delete |
| `procs.py` | finds running Claude Code processes (`~/.claude/sessions/*.json` + `/proc`), stops them |
| `ui.py` | whiptail dialogs |
| `app.py` | the menu and its actions |
| `banner.py` | figlet banner, font lookup |
| `config.py` | reads `~/.config/claude-manage/config` |
| `palette.py` | color palettes (`palettes/*.conf`), `NEWT_COLORS` for whiptail |
| `claude_theme.py` | Claude Code theme made from the palette |
| `cli.py` | `cm` entry point |

## Tests

```sh
python -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

The tests use a throwaway data directory and a scripted UI; they never touch
`~/.claude`.
