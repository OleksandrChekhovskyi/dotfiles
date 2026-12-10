# Dotfiles

Personal dotfiles managed via symlinks.

## Structure

- `home/` — mirrors `$HOME`; each file is symlinked to its corresponding path under `~`
- `home.macos/` — macOS overlay; files override or add to `home/` on macOS
- `home.linux/`, `home.freebsd/`, `home.openbsd/` — optional OS overlays
- `install.sh` — creates symlinks and backs up files under `~/.dotfiles-backup/<timestamp>/`
- `plugins.py` / `plugins.json` / `plugins.lock` — pinned Vim and Neovim plugin checkouts
- `treesitter.py` / `treesitter.json` — Tree-sitter parsers and queries built for Neovim
- `~/.profile.local` — machine-specific environment and secrets (not tracked)
- `~/.bashrc.local` — machine-specific Bash interactive config (not tracked)

## Adding a new dotfile

1. Place the file under `home/` at its path relative to `$HOME`, e.g. `home/.config/git/ignore`.
2. Put OS-specific files at the same path under the matching `home.<os>/` overlay.
3. Run `./install.sh`.

## Portability

- Shared shell scripts must be portable across Linux, macOS, FreeBSD, and OpenBSD. Check with `sh -n`.
- Keep `install.sh`, `home/.profile`, `home/.shrc`, and `home/.local/bin/` scripts POSIX `sh`.
- Keep Bash-only behavior in `home/.bashrc`; shared interactive settings belong in `home/.shrc`.
- Avoid GNU-only flags in shared files. Use `uname` or an OS overlay when behavior must differ.

## Testing

```sh
make          # lint, then tests
make tests    # python3 -m unittest discover -s tests
make lint     # ruff format --check, ruff check, ty check
```

`make lint` skips ruff or ty with a warning where it is not installed. Its rules live in
`ruff.toml` and `ty.toml`; run `ruff format` on Python files you touch. Python commands without a
`.py` extension, such as `home.linux/.local/bin/desktop-status`, must be listed in both files.

The Python tests use temporary local Git repositories and stub checkouts, never the network or
installed plugins and parsers.

For interactive shell, editor, or tmux changes, use a dedicated tmux test session: `new-session -d`,
`send-keys`, and `capture-pane -p`. Scope cleanup to the exact session you created (`kill-session -t`)
or PID you captured at launch. The user or agent may itself be inside tmux: never use `kill-server`
or broad `pkill` / `killall` commands that could terminate their sessions or your own.

## Conventions

- Keep source files and Markdown prose approximately under 100 columns.
- Follow [docs/code-style.md](docs/code-style.md) for naming, structure, and comments.
- Keep `README.md` a short tour of workflows worth borrowing. Keep repo-wide setup and usage in
  `docs/setup.md`, and document individual settings in their config files when needed.
- Keep Sway (Wayland) and i3 (X11) shortcuts and behavior aligned where practical. When changing
  one, check the other, but don't force parity for platform-specific features.
- Keep machine-specific paths and secrets in `~/.profile.local`, never in tracked files.
- `install.sh` is idempotent; re-running it skips already-correct symlinks.

## Commit Messages

- Use an area prefix like `nvim:` or `tmux:` for scoped changes; omit it for general repository
  updates. When a change spans closely related areas, join them with `/`, as in `vim/nvim:`.
- Write the subject in sentence case after the prefix and end it with a period. Use past tense for
  changes made ("Disabled focus follows mouse.") or present tense to state how things behave from
  now on ("Show battery status and time in the status bar.").
- A subject alone is fine for straightforward changes. For non-trivial changes, add a blank line
  and a brief body explaining why the change was made and summarizing what changed. The body is
  free-form; use whatever tense reads naturally. Wrap body prose at roughly 80–90 columns.
- For non-trivial commits, write the message to a temporary file and check its line breaks and
  wrapping before passing it to `git commit -F`.
