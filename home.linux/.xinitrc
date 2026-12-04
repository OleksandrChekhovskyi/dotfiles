#!/bin/sh
# Start the i3 session when invoked by startx.

# Load machine-local X settings such as DPI, if configured.
if [ -r "$HOME/.Xresources" ]; then
    xrdb -merge "$HOME/.Xresources"
fi

# Preserve distro session hooks (including the systemd/D-Bus environment on Arch).
for hook in /etc/X11/xinit/xinitrc.d/?*.sh; do
    if [ -f "$hook" ] && [ -x "$hook" ]; then
        . "$hook"
    fi
done
unset hook

exec i3
