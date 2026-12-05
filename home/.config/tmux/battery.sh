#!/bin/sh

# Include spacing only when a battery is present. Report each battery separately.
# A trailing + or - shows the charge rising or falling; none means it is steady
# (full, or plugged in but held below full).
case $(uname -s) in
    Linux)
        for battery in /sys/class/power_supply/*; do
            [ "$(cat "$battery/type" 2>/dev/null)" = Battery ] || continue
            [ "$(cat "$battery/scope" 2>/dev/null)" != Device ] || continue
            [ "$(cat "$battery/present" 2>/dev/null)" != 0 ] || continue
            capacity=$(cat "$battery/capacity" 2>/dev/null)
            case $capacity in
                ''|*[!0-9]*) continue ;;
            esac
            [ "$capacity" -le 100 ] || continue
            status=$(cat "$battery/status" 2>/dev/null)
            case $status in
                Charging) status=+ ;;
                Discharging) status=- ;;
                *) status= ;;
            esac
            printf 'BAT %s%%%s   ' "$capacity" "$status"
        done
        ;;
    Darwin)
        LC_ALL=C pmset -g batt 2>/dev/null | awk -F ';' '
            match($1, /[0-9]+%/) {
                capacity = substr($1, RSTART, RLENGTH)
                state = $2
                gsub(/^[[:space:]]+|[[:space:]]+$/, "", state)
                status = ""
                if (state == "charging" || state == "finishing charge") status = "+"
                if (state == "discharging") status = "-"
                printf "BAT %s%s   ", capacity, status
            }
        '
        ;;
esac
