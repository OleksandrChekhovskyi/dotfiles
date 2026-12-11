#!/bin/sh
# Start the i3 session when invoked by startx.

# Load machine-local X settings such as DPI, if configured.
if [ -r "$HOME/.Xresources" ]; then
    xrdb -merge "$HOME/.Xresources"
fi

# Login managers set the desktop name from i3.desktop; startx doesn't.
export XDG_CURRENT_DESKTOP=i3

# Load the X session environment shared with login managers.
if [ -r "$HOME/.xprofile" ]; then
    . "$HOME/.xprofile"
fi

# Preserve distro session hooks (including the systemd/D-Bus environment on Arch).
for hook in /etc/X11/xinit/xinitrc.d/?*.sh; do
    if [ -f "$hook" ] && [ -x "$hook" ]; then
        . "$hook"
    fi
done
unset hook

exec i3
