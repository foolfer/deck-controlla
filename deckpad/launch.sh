#!/bin/bash
# DeckPad launcher. Add this file to Steam as a non-Steam game and start it
# from Game Mode. Closing the game stops DeckPad and gives the USB port back.
#
# Logs: ~/.local/state/deckpad.log         (DeckPad output, last run)
#       ~/.local/state/deckpad-launch.log  (how the launcher started)

# Steam injects its overlay into every game; it is useless here and only
# prints "wrong ELF class" warnings.
unset LD_PRELOAD

STATE="$HOME/.local/state"
LOG="$STATE/deckpad.log"
LAUNCH_LOG="$STATE/deckpad-launch.log"
STARTED="$STATE/deckpad.started"
mkdir -p "$STATE"

if [ -z "$DECKPAD_INNER" ]; then
    {
        echo "=== $(date) launch: $0 $*"
        echo "DISPLAY=$DISPLAY WAYLAND_DISPLAY=$WAYLAND_DISPLAY XDG_SESSION_TYPE=$XDG_SESSION_TYPE"
    } >"$LAUNCH_LOG"
    export DECKPAD_INNER=1
    rm -f "$STARTED"
    # Try to show the output in a terminal window. In Game Mode Konsole
    # doesn't always start; if it doesn't, run DeckPad without a window.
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

if [ ! -f /etc/deckpad/deckpad.py ] || \
   ! sudo -n -l /usr/bin/python3 /etc/deckpad/deckpad.py run >/dev/null 2>&1; then
    pause_and_exit "DeckPad is not installed, or a SteamOS update removed it.
Go to Desktop Mode, open Konsole in the deck-controlla folder and run:  ./install.sh"
fi

# Launch options may start with "test" or "check"; anything else goes to "run".
cmd=run
case "$1" in test|check) cmd=$1; shift ;; esac

sudo -n /usr/bin/python3 /etc/deckpad/deckpad.py "$cmd" "$@" 2>&1 | tee "$LOG"
status=${PIPESTATUS[0]}
[ "$status" -eq 0 ] || pause_and_exit "DeckPad stopped with an error (see above)."
[ "$cmd" = check ] && pause_and_exit "Check finished."
exit 0
