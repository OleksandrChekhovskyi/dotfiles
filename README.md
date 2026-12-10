# Dotfiles

Personal dotfiles for Linux, macOS, FreeBSD, and OpenBSD, installed as symlinks with OS overlays.

## Install

```sh
git clone https://github.com/OleksandrChekhovskyi/dotfiles ~/source/dotfiles
cd ~/source/dotfiles
./install.sh
```

Existing files move to `~/.dotfiles-backup/<timestamp>/`; reruns skip correct symlinks.

## Layout

- `home/` mirrors `$HOME` and contains shared files.
- `home.macos/`, `home.linux/`, `home.freebsd/`, and `home.openbsd/` are optional overlays.
- An overlay file replaces the corresponding shared file on that OS.

For example, `home.freebsd/.config/example` overrides `home/.config/example` on FreeBSD.

## Terminal keys

tmux binds Alt+hjkl to panes and Alt+Arrow to windows. On macOS, Alacritty sends the same
keys for Cmd, which is where Linux has Alt on a keyboard switched between PC and Mac modes.
Ctrl+' types a backtick on both, and Ctrl+Shift+C / Ctrl+Shift+V copy and paste on both.

On macOS, move the "Hide alacritty" menu shortcut off Cmd+H so Alacritty receives it:

```sh
defaults write org.alacritty NSUserKeyEquivalents -dict-add "Hide alacritty" '@~^$h'
```

## Plugins and parsers

Editor plugins and Neovim's Tree-sitter parsers are installed outside this repository by two
scripts. Both need the network, so `install.sh` never runs them and stays offline. Both reconcile
what is on disk against a tracked JSON manifest, and neither editor repeats the list in its own
config, so a sync is enough to make a machine match the checked-in configuration.

- `plugins.py` checks out pinned Git repositories into the Vim and Neovim package directories.
  `plugins.json` declares groups, targets, and branch/tag refs; `plugins.lock` pins exact commits.
  Two groups are defined, `vim` and `nvim`. Each names its editor, which builds the group's
  help indexes; a group whose editor is not installed is reported as skipped and left alone.
  `sync` and `status` cover both groups unless one is named, so they do whatever a machine's
  editors call for; `update` takes a group, or `--all` to bump every pin.
- `treesitter.py` builds Neovim's Tree-sitter parsers and installs their queries.
  `treesitter.json` lists the languages. Revisions and query files come from the pinned
  `nvim-treesitter` checkout, so `plugins.lock` pins the parsers too.

```sh
./plugins.py sync                   # Install the locked revisions, drop removed ones
./plugins.py update nvim fzf-lua    # Bump one plugin and its lock entry
./treesitter.py sync                # Rebuild parsers that moved, drop unpinned ones
```

To set up or update a machine, run `./install.sh` and then those two syncs, `treesitter.py` last:
parsers do not follow an `nvim-treesitter` bump on their own. `treesitter.py` skips its work
entirely when Neovim is missing, so both syncs are safe on a machine with only one editor, or
neither. Both scripts accept `status` and `--dry-run`. Track `plugins.json`, `plugins.lock`,
and `treesitter.json` in Git.

Forks are developed in place. `link` replaces a plugin's checkout with a symlink to a clone of
your own, so the editor loads the work tree you edit and nothing has to be pushed to try it.

```sh
./plugins.py link nvim neo-tree.nvim ~/extern/neovim-plugins/neo-tree.nvim
./plugins.py unlink nvim neo-tree.nvim
```

Links are machine-local and stay out of `plugins.json`. `sync` moves a linked clone to its pin,
following a rebased fork, but only when its work tree is clean and its commits are already on the
remote; otherwise it reports why the clone stayed. `update` still takes the pin from the remote, so
push before bumping the lock, and `unlink` restores the pinned checkout on the next sync.

Each script's header comment is the reference for its manifest format, update workflow, and how it
handles removals, state, and failures. `--help` prints it.

## Shell setup

The shell files are split by responsibility:

| File | Role |
| --- | --- |
| `~/.profile` | Login environment: `PATH`, `EDITOR`, `ENV`, and local environment |
| `~/.shrc` | Interactive settings shared by Bash, FreeBSD `sh`, and OpenBSD `ksh` |
| `~/.bashrc` | Bash-only history, bindings, and local interactive configuration |
| `~/.bash_profile` | Bash login bridge that loads `.profile` and `.bashrc` |

Typical loading paths are:

```text
Bash login:                 .bash_profile -> .profile + .bashrc -> .shrc
Bash interactive non-login: .bashrc -> .shrc
FreeBSD/OpenBSD login:      .profile -> .shrc through ENV
BSD interactive non-login:  .shrc through inherited ENV
```

Non-interactive scripts normally load none of these files.

## Machine-local configuration

Put exported environment variables, paths, and secrets in `~/.profile.local`:

```sh
export ANTHROPIC_API_KEY='...'
export OPENAI_API_KEY='...'
```

Protect files containing secrets:

```sh
chmod 600 ~/.profile.local
```

Use `~/.bashrc.local` only for machine-specific Bash aliases, functions, or bindings.
Neither local file is tracked.

The hostname is bright white by default; set an ANSI SGR color in `~/.profile.local`:

```sh
export DOTFILES_PROMPT_HOST_COLOR='1;31'  # bright red
```

Common values include blue (`1;34`), magenta (`1;35`), and cyan (`1;36`). Exported shell
variables are inherited by child processes; system services need environment configuration through
their service manager instead.

On Linux, put machine-specific settings, such as monitor layout, in
`~/.config/sway/local.conf` or `~/.config/i3/local.conf` (for example, to run `xrandr` on X11).
Each window manager loads its own file last if it exists; both stay outside the repo.

## Agent skills

`home/.agents/skills/` holds skills for agents that read `~/.agents/skills`, such as hax. Claude
Code reads only `~/.claude/skills`, so `install.sh` links that directory to `~/.agents/skills`, and
a skill installed in either place serves both. A skill that was only in `~/.claude/skills` moves
to the backup with that directory; move it into `~/.agents/skills`.

## Playwright CLI

Global npm packages install under `~/.local`, whose `bin/` is on `PATH`. `~/.npmrc` also skips
versions published less than 3 days ago, so a compromised release is likely pulled before it
reaches the machine; pass `--min-release-age=0` to take a fresh one anyway.

```sh
npm install -g @playwright/cli@latest
```

Link its agent skill into the shared skill directory once per machine, after `install.sh`. The link
points into the npm package, so the skill follows every CLI upgrade:

```sh
ln -sfn ~/.local/lib/node_modules/@playwright/cli/skills/playwright-cli \
  ~/.agents/skills/playwright-cli
```

`~/.playwright/cli.config.json` launches the system Chromium or Chrome through
`playwright-chromium`, with Chromium's sandbox on, so no Playwright browser download is needed.
Its `show` dashboard only opens in Playwright's own browsers, so run `playwright-dashboard` instead
to open it in the default browser until Ctrl-C. Snapshots and logs land in `.playwright-cli/` under
the current directory, which the global Git ignore excludes.

Where the browser lookup falls short, set the binary in `~/.profile.local`:

```sh
export PLAYWRIGHT_CHROMIUM=/opt/chromium/chrome
```
