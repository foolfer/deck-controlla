#!/bin/bash
# DeckPad launcher. Add this file to Steam as a non-Steam game and start it
# from Game Mode. Closing the game stops DeckPad and gives the USB port back.

LOG="$HOME/.local/state/deckpad.log"
mkdir -p "$(dirname "$LOG")"

# Show output in a terminal window when started from Steam.
if [ -z "$DECKPAD_IN_TERMINAL" ] && [ ! -t 1 ] && command -v konsole >/dev/null; then
    export DECKPAD_IN_TERMINAL=1
    exec konsole --hide-menubar --hide-tabbar -e "$0" "$@"
fi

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
