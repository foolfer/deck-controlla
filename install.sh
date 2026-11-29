#!/bin/bash
# DeckPad installer for the Steam Deck.
#
# Easiest: in Desktop Mode, download "Install DeckPad.desktop" from the
# project page and double-click it. That runs this script, which downloads
# DeckPad and walks you through the rest with dialogs.
#
#   install.sh             install / repair from the files next to this script
#                          (or download them if they aren't there)
#   install.sh --download  download the newest version first (update)

REPO="${DECKPAD_REPO:-foolfer/deck-controlla}"
REF="${DECKPAD_REF:-main}"
URL="${DECKPAD_URL:-https://github.com/$REPO/archive/refs/heads/$REF.tar.gz}"

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

if [ "$1" != --download ] && [ -f "$HERE/deckpad/setup.sh" ] && [ -f "$HERE/deckpad/deckpad.py" ]; then
    exec bash "$HERE/deckpad/setup.sh" install "$HERE"
fi

say_error() {
    if [ -n "$DISPLAY$WAYLAND_DISPLAY" ] && command -v zenity >/dev/null; then
        zenity --error --title=DeckPad --width=460 --text="$1" 2>/dev/null
    elif [ -n "$DISPLAY$WAYLAND_DISPLAY" ] && command -v kdialog >/dev/null; then
        kdialog --title DeckPad --error "$1" 2>/dev/null
    else
        echo "ERROR: $1" >&2
    fi
}

TMP=$(mktemp -d "${TMPDIR:-/tmp}/deckpad-install.XXXXXX") || exit 1
download() {
    curl -fsSL --retry 2 -o "$TMP/deckpad.tar.gz" "$URL" &&
        tar -xzf "$TMP/deckpad.tar.gz" -C "$TMP"
}

if [ -n "$DISPLAY$WAYLAND_DISPLAY" ] && command -v zenity >/dev/null; then
    download >"$TMP/log" 2>&1 &
    pid=$!
    ( while kill -0 $pid 2>/dev/null; do sleep 0.3; done ) |
        zenity --progress --pulsate --auto-close --no-cancel --title=DeckPad \
            --width=420 --text="Downloading DeckPad..." 2>/dev/null
    wait $pid
    ok=$?
else
    echo "Downloading DeckPad..."
    download
    ok=$?
fi

SRC=$(dirname "$(dirname "$(find "$TMP" -mindepth 3 -maxdepth 3 -path '*/deckpad/setup.sh' | head -n1)")")
if [ $ok -ne 0 ] || [ ! -f "$SRC/deckpad/setup.sh" ]; then
    say_error "Could not download DeckPad from
$URL

Check that the Deck is connected to the internet and try again."
    rm -rf "$TMP"
    exit 1
fi

bash "$SRC/deckpad/setup.sh" install "$SRC"
rc=$?
rm -rf "$TMP"
exit $rc
