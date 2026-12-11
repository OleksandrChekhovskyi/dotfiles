# Setting up the dotfiles

Personal dotfiles for Linux, macOS, FreeBSD, and OpenBSD, installed as symlinks with OS overlays.

## Install

```sh
git clone https://github.com/OleksandrChekhovskyi/dotfiles ~/source/dotfiles
cd ~/source/dotfiles
./install.sh
./plugins.py sync
./treesitter.py sync
```

`install.sh` backs up existing files in `~/.dotfiles-backup/<timestamp>/`; reruns skip correct
symlinks. The last two commands are separate network steps for the editors (see
[Plugins and parsers](#plugins-and-parsers)). Skip them for a shell-only setup.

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
scripts that reconcile the disk with tracked manifests. Both need the network, so `install.sh`
never runs them.

- `plugins.py` checks out the Vim and Neovim plugins pinned in `plugins.json` and `plugins.lock`.
- `treesitter.py` builds the parsers listed in `treesitter.json` from the pinned `nvim-treesitter`.

```sh
./plugins.py sync                   # Install the locked revisions, drop removed ones
./plugins.py update nvim fzf-lua    # Bump one plugin and its lock entry
./treesitter.py sync                # Rebuild parsers that moved, drop unpinned ones
```

To set up or update a machine, run `./install.sh` and then those two syncs, `treesitter.py` last.
Each skips the work for an editor the machine lacks. Forks are developed in place by linking a
plugin to your own clone:

```sh
./plugins.py link nvim neo-tree.nvim ~/extern/neovim-plugins/neo-tree.nvim
./plugins.py unlink nvim neo-tree.nvim
./plugins.py sync nvim                # Restore the pinned checkout
```

Each script's `--help` describes its commands and manifest.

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

Both use `~/.local/share/wallpaper` as the wallpaper, or black without it. Make it a symlink to
any image (`ln -s ~/Pictures/beach.jpg ~/.local/share/wallpaper`) and reload. swaylock shows it
too; i3lock locks to black, as it reads only PNG. To give one sway output its own image, add
`output eDP-1 bg ~/Pictures/other.jpg fill` to sway's `local.conf`. i3 relies on `feh`,
`i3lock`, and `xss-lock` for the wallpaper and locking, and on `xprop` to stop the night light
when the X server exits.

Both warm the screen at night with `gammastep`, through `night-light`, which takes sunrise and
sunset from the location of the time zone's principal city, such as Kyiv for `Europe/Kyiv`.
For a more precise location, or a zone without a city such as `UTC`, set one in
`~/.profile.local` and log in again:

```sh
export NIGHT_LIGHT_LOCATION=49.84:24.03  # LAT:LON, here Lviv
```

If changing gamma during i3 startup blanks the screen, delay night light on that machine.
Set `I3_NIGHT_LIGHT_DELAY` in `~/.profile.local` and log in again:

```sh
export I3_NIGHT_LIGHT_DELAY=15  # seconds after i3 starts
```

The default is `0` (no delay). Use `off` to disable i3's night-light autostart entirely.
Neither setting affects Sway.

Put SSH hosts and per-machine options, such as `UseKeychain yes` on macOS, in
`~/.ssh/config.local`. ssh keeps the first value it reads, so `~/.ssh/config` includes it before
its shared settings, letting it override them.

## Linux desktop sessions

Standalone window managers such as sway and i3 can run alongside Plasma for the same user, so
all sessions share one systemd user manager and D-Bus session bus. Session-specific settings key
on the colon-separated `XDG_CURRENT_DESKTOP` list:

- `plasma-.service.d/` and `kde-.service.d/` drop-ins run Plasma's user services only when the
  list includes `KDE`. `~/.local/share/dbus-1/services/org.kde.kded6.service` routes kded through
  `plasma-kded6.service` so the same rule applies to it.
- The accessibility bus starts everywhere except the window managers listed in its
  `skip-in-standalone-wms.conf` drop-in.
- `sway-` and `i3-` prefixed portal and default-application files apply only in those sessions.

A failed `ExecCondition` skips the unit, and the D-Bus activation that requested it fails
immediately.

Login managers set `XDG_CURRENT_DESKTOP` from the session file; neither window manager sets it
itself. From a TTY, start sway with `start-sway` and i3 with `startx`, which do the same.

`start-sway` and `~/.xprofile` also set `QT_QPA_PLATFORMTHEME=kde`, so Qt apps use Plasma's
widget style and the color scheme saved in `~/.config/kdeglobals`, such as Breeze Dark. This
needs `plasma-integration`; without it Qt falls back to its own light style. A login manager
that starts sway directly skips `start-sway`, and the theme with it.

All sessions share one ssh-agent, socket-activated by the user manager; enable it once:

```sh
systemctl --user enable --now ssh-agent.socket
```

`~/.profile` and `~/.config/environment.d/ssh-agent.conf` point `SSH_AUTH_SOCK` at it. With
`AddKeysToAgent yes` set in `~/.ssh/config`, a key stays after its first passphrase prompt until
the user manager stops at the last logout. Plasma's login also unlocks KWallet, where ksshaskpass
can save passphrases across logins; a TTY login doesn't.

These sessions open folders in Dolphin, or in pcmanfm-qt where Dolphin isn't installed;
pcmanfm-qt needs `gvfs` for its trash and removable drives.

## Fonts

Alacritty, foot, the sway and i3 bars, and rofi ask fontconfig for `monospace`, which
`~/.config/fontconfig/conf.d/50-monospace.conf` points at Source Code Pro. To use another family
on one machine, prefer it in `~/.config/fontconfig/local.conf` and restart the programs:

```xml
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <alias>
    <family>monospace</family>
    <prefer><family>JetBrains Mono</family></prefer>
  </alias>
</fontconfig>
```

`fc-match monospace` shows the result. Sizes stay with each program; override them in
`~/.config/alacritty/local.toml`, in sway's `local.conf` with `font pango:monospace 9`, or in
`~/.config/rofi/local.rasi` with `configuration { font: "monospace 11"; }`. Without that file,
rofi warns that the optional import is missing.

On macOS, Alacritty names its font in `macos.toml`, since CoreText ignores fontconfig. Plasma
keeps its own fixed-width font in `~/.config/kdeglobals` for Qt apps and passes it to GTK; pick
the same family in System Settings to match.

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
