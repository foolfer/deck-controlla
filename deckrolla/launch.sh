#!/bin/bash
# Deckrolla launcher. The installer adds it to Steam as a non-Steam game;
# start it from Game Mode. The gamepad starts right away and the Deckrolla
# window shows its status, with Test controls, Troubleshoot and Settings.
# Closing the game (or "Stop Deckrolla" + "Quit") gives the USB port back.
#
# It needs no sudo: it asks the Deckrolla system service (set up by the
# installer) to start, by writing a request file the service watches.
#
# Options come from ~/.config/deckrolla/options (Deckrolla Settings), followed
# by the shortcut's Steam launch options, if any ("test" or "check" as
# launch options run those diagnostics in a terminal instead).
#
# Logs: ~/.local/state/deckrolla.log         (Deckrolla output, last run)
#       ~/.local/state/deckrolla-launch.log  (how the launcher started)

# Steam starts games with its overlay preloaded and its own runtime
# libraries first in the library path. Both can break desktop programs such
# as the window (zenity), and the overlay fills the log with noise, so start
# over without them.
if [ -n "$LD_PRELOAD$LD_LIBRARY_PATH" ] && [ -z "$DECKROLLA_CLEAN_ENV" ]; then
    export DECKROLLA_CLEAN_ENV=1 DECKROLLA_STEAM_LIBS="${LD_LIBRARY_PATH:0:150}"
    exec env -u LD_PRELOAD -u LD_LIBRARY_PATH bash "$0" "$@"
fi
unset LD_PRELOAD LD_LIBRARY_PATH

SELF_DIR=$(cd "$(dirname "$0")" && pwd)
if [ -f "$SELF_DIR/deckrolla/app.sh" ]; then DECKROLLA_DIR="$SELF_DIR/deckrolla"; else DECKROLLA_DIR="$SELF_DIR"; fi
STATE="$HOME/.local/state"
REQ_DIR="$STATE/deckrolla"
REQ="$REQ_DIR/request"
LOG="$STATE/deckrolla.log"
LAUNCH_LOG="$STATE/deckrolla-launch.log"
STARTED="$STATE/deckrolla.started"
SERVICE_LOG=/run/deckrolla/deckrolla.log
mkdir -p "$REQ_DIR"

# ---------------------------------------------------------------- service

svc_running() {  # true while the gamepad is running or starting
    [ -e "$REQ" ] || return 1
    systemctl is-active --quiet deckrolla.service && return 0
    # just requested: give the service a few seconds to come up
    [ $(( $(date +%s) - $(stat -c %Y "$REQ" 2>/dev/null || echo 0) )) -lt 5 ]
}

svc_start() {  # returns 0 once the service runs (or ended on its own)
    local options args state
    options=$(head -n1 "$HOME/.config/deckrolla/options" 2>/dev/null)
    case "$LAUNCH_ARGS" in
        test*|check*) args="$LAUNCH_ARGS" ;;
        *) args="$options $LAUNCH_ARGS" ;;
    esac
    printf '%s\n%s\n' "$$" "$args" >"$REQ.tmp" && mv -f "$REQ.tmp" "$REQ"
    for _ in $(seq 1 40); do
        state=$(systemctl is-active deckrolla.service 2>/dev/null)
        if [ "$state" = active ] || [ "$state" = activating ] || [ ! -e "$REQ" ]; then
            sleep 0.3
            return 0
        fi
        sleep 0.25
    done
    return 1
}

svc_stop() {
    rm -f "$REQ"
    for _ in $(seq 1 40); do
        systemctl is-active --quiet deckrolla.service || return 0
        sleep 0.25
    done
}

installed() {
    [ -f /etc/deckrolla/deckrolla.py ] && systemctl is-active --quiet deckrolla.path
}

NOT_INSTALLED="Deckrolla needs to be set up again (a SteamOS update can remove its system part).

Switch to Desktop Mode, open the application menu and start <b>Deckrolla Repair</b>. Then come back and start Deckrolla again."

# ---------------------------------------------------------------- start

LAUNCH_ARGS="$*"
GUI=
# "report": the Desktop Mode menu entry "Deckrolla Report a problem". It
# keeps its own log so the log of the last real launch stays for the report.
REPORT_MODE=
if [ "$LAUNCH_ARGS" = report ]; then
    REPORT_MODE=1
    LAUNCH_LOG="$STATE/deckrolla-report.log"
fi
# Game Mode (gamescope) only shows X11 windows; GTK must not try Wayland,
# and its simplest renderer is enough for a dialog.
[ -n "$DISPLAY" ] && export GDK_BACKEND=x11
export GSK_RENDERER=cairo
# Deckrolla's own GTK style (big touch buttons), for its windows only.
[ -d "$DECKROLLA_DIR/gtk" ] && export XDG_CONFIG_HOME="$DECKROLLA_DIR/gtk"
if [ -z "$DECKROLLA_NO_GUI" ] && [ -n "$DISPLAY$WAYLAND_DISPLAY" ] && command -v zenity >/dev/null \
        && [ -f "$DECKROLLA_DIR/app.sh" ]; then
    case "$LAUNCH_ARGS" in test*|check*) ;; *) GUI=1 ;; esac
fi

if [ -z "$DECKROLLA_INNER" ]; then
    {
        echo "=== $(date) launch: $0 $*"
        echo "DISPLAY=$DISPLAY WAYLAND_DISPLAY=$WAYLAND_DISPLAY XDG_SESSION_TYPE=$XDG_SESSION_TYPE GDK_BACKEND=$GDK_BACKEND GUI=${GUI:-no}"
        echo "XDG_CURRENT_DESKTOP=$XDG_CURRENT_DESKTOP SteamAppId=$SteamAppId Steam libs: ${DECKROLLA_STEAM_LIBS:-none}"
        echo "zenity $(zenity --version 2>&1 | head -n1), bash $BASH_VERSION, Deckrolla $(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$DECKROLLA_DIR/deckrolla.py" 2>/dev/null)"
    } >"$LAUNCH_LOG"
    export DECKROLLA_INNER=1
    rm -f "$STARTED"
    # Without the window, show the output in a terminal. In Game Mode
    # Konsole doesn't always start; if it doesn't, run without a window.
    if [ -z "$GUI" ] && [ ! -t 1 ] && command -v konsole >/dev/null; then
        echo "starting konsole" >>"$LAUNCH_LOG"
        konsole --hide-menubar --hide-tabbar -e "$0" "$@" >>"$LAUNCH_LOG" 2>&1
        echo "konsole exited with $?" >>"$LAUNCH_LOG"
        [ -f "$STARTED" ] && exit 0
        echo "konsole did not run Deckrolla; running without a window" >>"$LAUNCH_LOG"
    fi
    [ -n "$GUI" ] || exec "$0" "$@" </dev/null >>"$LAUNCH_LOG" 2>&1
    exec >>"$LAUNCH_LOG" 2>&1
fi

touch "$STARTED"

pause_and_exit() {
    echo
    echo "$1"
    echo "(This window closes in 60 seconds. Log: $LOG)"
    sleep 60
    exit 1
}

if [ -n "$GUI" ]; then
    # shellcheck source=ui.sh
    . "$DECKROLLA_DIR/ui.sh"
    # shellcheck source=options.sh
    . "$DECKROLLA_DIR/options.sh"
    # shellcheck source=app.sh
    . "$DECKROLLA_DIR/app.sh"
    if [ -n "$REPORT_MODE" ]; then
        report_problem
        exit 0
    fi
fi

if ! installed; then
    if [ -n "$GUI" ]; then
        zenity --error --title=Deckrolla --width=900 --text="<span size='x-large'><b>Deckrolla needs a repair</b></span>

<span size='large'>$NOT_INSTALLED</span>" 2>/dev/null
        exit 1
    fi
    pause_and_exit "$(echo "$NOT_INSTALLED" | sed 's/<[^>]*>//g')"
fi

if [ -e "$REQ" ]; then
    old_pid=$(head -n1 "$REQ" 2>/dev/null)
    if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
        [ -n "$GUI" ] && { ui_info "Deckrolla is already running."; exit 0; }
        pause_and_exit "Deckrolla is already running."
    fi
    rm -f "$REQ"
fi

TAIL_PID=
COPY_PID=
cleanup() {
    rm -f "$REQ" "$REQ_DIR/dark" "$REQ_DIR/rumble-test"
    [ -n "$TAIL_PID" ] && kill "$TAIL_PID" 2>/dev/null
    [ -n "$COPY_PID" ] && kill "$COPY_PID" 2>/dev/null
    [ -r "$SERVICE_LOG" ] && cp "$SERVICE_LOG" "$LOG" 2>/dev/null
}
rm -f "$REQ_DIR/dark" "$REQ_DIR/rumble-test"
trap cleanup EXIT
trap 'exit 0' INT TERM HUP

# Keep a copy of the log in the home folder, even if we get killed.
( while sleep 1; do [ -r "$SERVICE_LOG" ] && cp "$SERVICE_LOG" "$LOG" 2>/dev/null; done ) &
COPY_PID=$!

if [ -n "$GUI" ]; then
    # Write the request first so the window shows "Starting…" right away.
    printf '%s\n%s\n' "$$" "$(head -n1 "$HOME/.config/deckrolla/options" 2>/dev/null) $LAUNCH_ARGS" \
        >"$REQ.tmp" && mv -f "$REQ.tmp" "$REQ"
    app_main
    exit 0
fi

# ---------------------------------------------------------------- terminal

echo "Starting Deckrolla..."
if ! svc_start && [ -e "$REQ" ]; then
    systemctl status deckrolla.service deckrolla.path --no-pager 2>&1 | tail -n 20
    pause_and_exit "The Deckrolla service did not start (see above)."
fi

tail -n +1 -F "$SERVICE_LOG" 2>/dev/null &
TAIL_PID=$!

# The service deletes the request when it stops on its own (error, or
# after "check"). If we are closed instead, the trap deletes it.
misses=0
while [ -e "$REQ" ] && [ "$misses" -lt 8 ]; do
    sleep 0.5
    if systemctl is-active --quiet deckrolla.service; then misses=0; else misses=$((misses + 1)); fi
done
sleep 0.5
pause_and_exit "Deckrolla stopped (see above)."
