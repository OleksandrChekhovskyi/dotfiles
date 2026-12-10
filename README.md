# Dotfiles

Dotfiles for Linux, macOS, FreeBSD, and OpenBSD, from shell settings to desktop apps and window
managers. If you're looking for ideas to borrow, start with the [Neovim config](home/.config/nvim/init.lua):
it connects everyday editing with Git history and code review. It's a daily driver IDE-like setup
for your terminal, yet still starts instantly.

## Work on a project

![Neo-tree beside init.lua, with plugins.json open in a second buffer tab.](docs/images/neovim-workspace.png)

Keep the project tree in view while switching between files. `H` and `L` select the previous
and next buffers; `Space Space` finds another file by name. `Space e` toggles the Neo-tree
sidebar, while `-` browses directories in the editing pane without having to use the sidebar
(oil.nvim style, but with neo-tree instead).

## Find out why a line changed

![Gitsigns blame beside init.lua, with the lines from the symlink fix highlighted.](docs/images/neovim-blame.png)

Why does the browser call `bufname()`? With the cursor on that line, `Space g b` opens Gitsigns
blame beside the source. The highlighted block picks out the commit that introduced the call.

## Review the change in context

![Diffview showing the old and new path lookup side by side in Alacritty.](docs/images/neovim-diffview.png)

Press `d` in blame and Diffview opens that commit at the same file and line. The patch explains
the choice: `bufname()` keeps the symlinked path you opened, so the browser reveals the file where
you expect it. `Space g m` shows the commit message; `q` from the diff returns to blame.

To review your own work instead, `Space g d` opens pending changes, or repository history if the
tree is clean. In a narrow terminal, Diffview shows the patch inline rather than side by side.

## Develop a plugin fork in place and pin it for other machines

[`plugins.py`](plugins.py) manages plugins outside the editor so the clone you edit can also be
the plugin Neovim loads. For example, link a local clone of the Neo-tree fork:

```sh
./plugins.py link nvim neo-tree.nvim ~/extern/neovim-plugins/neo-tree.nvim
```

Edit and test in that clone while other machines use the existing pin. When a change is ready,
push it to the fork branch named in [`plugins.json`](plugins.json), then run:

```sh
./plugins.py update nvim neo-tree.nvim
```

This records the tip of the remote branch in [`plugins.lock`](plugins.lock), not an unpushed local
commit. Share the updated lockfile and other machines can install that revision with
`./plugins.py sync nvim`. The local clone stays linked for the next change.

## A review loop for coding agents

The [`review-loop` skill](home/.agents/skills/review-loop/SKILL.md) asks a fresh reviewer to read
the change each round. The editing agent checks each finding before fixing it and tells the next
reviewer which suggestions it declined and why. It runs on request, defaults to five rounds at
most, and can be borrowed without installing the dotfiles.

## Set up a machine

The [setup guide](docs/setup.md) covers the symlink installer and its backups, plugin and parser
sync, and machine-local settings. You don't need to run the installer to explore the config.
