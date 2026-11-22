#!/bin/bash
# Run in Desktop Mode from Konsole:  ./install.sh
# Run it again after a SteamOS update if DeckPad says it is not installed.
set -e
cd "$(dirname "$0")"
chmod +x deckpad/launch.sh deckpad/deckpad.py
echo "DeckPad needs your password once (set one with 'passwd' if you never did)."
sudo /usr/bin/python3 deckpad/deckpad.py install
echo
sudo /usr/bin/python3 deckpad/deckpad.py check || true
echo
echo "Now add this file to Steam as a non-Steam game:"
echo "  $(pwd)/deckpad/launch.sh"
