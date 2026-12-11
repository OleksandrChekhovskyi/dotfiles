# Login/session environment.
export EDITOR="nvim"
export PATH="$HOME/.local/bin:$PATH"

# Suppress Sway's unsupported GPU driver warning at startup. Set here rather than in start-sway
# so login managers, which run sessions through a login shell, pass it on too.
export SWAY_UNSUPPORTED_GPU=true

# Use the systemd user ssh-agent.socket where it runs, unless an agent is already set, such as
# one forwarded over SSH. environment.d passes it only to systemd and D-Bus activation, not to
# sessions started from a TTY.
if [ -z "${SSH_AUTH_SOCK-}" ] && [ -S "${XDG_RUNTIME_DIR-}/ssh-agent.socket" ]; then
    export SSH_AUTH_SOCK="$XDG_RUNTIME_DIR/ssh-agent.socket"
fi

# FreeBSD sh and OpenBSD ksh read ENV for every interactive shell.
export ENV="$HOME/.shrc"

if [ -f "$HOME/.profile.local" ]; then
    . "$HOME/.profile.local"
fi
