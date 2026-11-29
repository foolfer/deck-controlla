#!/bin/bash
# DeckPad launcher. The installer adds it to Steam as a non-Steam game;
# start it from Game Mode. Closing the game stops DeckPad and gives the USB
# port back.
#
# It needs no sudo: it asks the DeckPad system service (set up by the
# installer) to start, by writing a request file the service watches.
#
# Options come from ~/.config/deckpad/options (written by "DeckPad
# Settings"), followed by the shortcut's Steam launch options, if any.
#
# Logs: ~/.local/state/deckpad.log         (DeckPad output, last run)
#       ~/.local/state/deckpad-launch.log  (how the launcher started)

# Steam injects its overlay into every game; useless here, and it only
# prints "wrong ELF class" warnings.
unset LD_PRELOAD

STATE="$HOME/.local/state"
REQ_DIR="$STATE/deckpad"
REQ="$REQ_DIR/request"
LOG="$STATE/deckpad.log"
LAUNCH_LOG="$STATE/deckpad-launch.log"
STARTED="$STATE/deckpad.started"
SERVICE_LOG=/run/deckpad/deckpad.log
mkdir -p "$REQ_DIR"

if [ -z "$DECKPAD_INNER" ]; then
    {
        echo "=== $(date) launch: $0 $*"
        echo "DISPLAY=$DISPLAY WAYLAND_DISPLAY=$WAYLAND_DISPLAY XDG_SESSION_TYPE=$XDG_SESSION_TYPE"
    } >"$LAUNCH_LOG"
    export DECKPAD_INNER=1
    rm -f "$STARTED"
    # Try to show the output in a terminal window. In Game Mode Konsole
    # doesn't always start; if it doesn't, run without a window.
    if [ ! -t 1 ] && command -v konsole >/dev/null; then
        echo "starting konsole" >>"$LAUNCH_LOG"
        konsole --hide-menubar --hide-tabbar -e "$0" "$@" >>"$LAUNCH_LOG" 2>&1
        rc=$?
        echo "konsole exited with $rc" >>"$LAUNCH_LOG"
        [ -f "$STARTED" ] && exit 0
        echo "konsole did not run DeckPad; running without a window" >>"$LAUNCH_LOG"
    fi
    exec "$0" "$@" </dev/null >>"$LAUNCH_LOG" 2>&1
fi

touch "$STARTED"

pause_and_exit() {
    echo
    echo "$1"
    echo "(This window closes in 60 seconds. Log: $LOG)"
    sleep 60
    exit 1
}

if [ ! -f /etc/deckpad/deckpad.py ] || ! systemctl is-active --quiet deckpad.path; then
    pause_and_exit "DeckPad needs to be set up again (a SteamOS update can remove its
system part). Switch to Desktop Mode, open the application menu and start
\"DeckPad Repair\". Then come back and start DeckPad again."
fi

if [ -e "$REQ" ]; then
    old_pid=$(head -n1 "$REQ" 2>/dev/null)
    if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
        pause_and_exit "DeckPad is already running."
    fi
    rm -f "$REQ"
fi

TAIL_PID=
cleanup() {
    rm -f "$REQ"
    [ -n "$TAIL_PID" ] && kill "$TAIL_PID" 2>/dev/null
    [ -r "$SERVICE_LOG" ] && cp "$SERVICE_LOG" "$LOG" 2>/dev/null
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP

# Ask the service to start. Saved settings come first, then launch options
# (which may also be "test" or "check" to diagnose).
OPTIONS=$(head -n1 "$HOME/.config/deckpad/options" 2>/dev/null)
case "$1" in
    test|check) ARGS="$*" ;;
    *) ARGS="$OPTIONS $*" ;;
esac
printf '%s\n%s\n' "$$" "$ARGS" >"$REQ.tmp" && mv -f "$REQ.tmp" "$REQ"
echo "Starting DeckPad..."

# Wait for the service to pick the request up.
for _ in $(seq 1 40); do
    state=$(systemctl is-active deckpad.service 2>/dev/null)
    [ "$state" = active ] || [ "$state" = activating ] || [ ! -e "$REQ" ] && break
    sleep 0.25
done
if [ "$state" != active ] && [ "$state" != activating ] && [ -e "$REQ" ]; then
    systemctl status deckpad.service deckpad.path --no-pager 2>&1 | tail -n 20
    pause_and_exit "The DeckPad service did not start (see above)."
fi
sleep 0.3

tail -n +1 -F "$SERVICE_LOG" 2>/dev/null &
TAIL_PID=$!

# The service deletes the request when it stops on its own (error, or
# after "check"). If we are closed instead, the trap deletes it.
misses=0
while [ -e "$REQ" ] && [ "$misses" -lt 8 ]; do
    sleep 0.5
    cp "$SERVICE_LOG" "$LOG" 2>/dev/null  # keep the log even if we get killed
    if systemctl is-active --quiet deckpad.service; then misses=0; else misses=$((misses + 1)); fi
done
sleep 0.5
pause_and_exit "DeckPad stopped (see above)."
