#!/bin/bash
# DeckPad setup: install / settings / uninstall, with dialogs.
#   setup.sh install SOURCE_DIR   install or repair from an unpacked copy
#   setup.sh settings             choose how DeckPad connects
#   setup.sh uninstall            remove DeckPad
# Normally started from "Install DeckPad" or the DeckPad entries in the
# Desktop Mode application menu, not by hand.

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=ui.sh
. "$HERE/ui.sh"
# shellcheck source=options.sh
. "$HERE/options.sh"

DEST="${DECKPAD_HOME:-$HOME/.local/share/deckpad}"
CONFIG_DIR="$HOME/.config/deckpad"
OPTIONS="$CONFIG_DIR/options"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor"
LAUNCHER="$DEST/DeckPad"
PYTHON=/usr/bin/python3
[ -x "$PYTHON" ] || PYTHON=$(command -v python3)
PW=

# ---------------------------------------------------------------- password

have_no_password() {
    # "passwd -S" prints "user NP ..." when no password is set.
    local st
    st=$(passwd -S "$USER" 2>/dev/null) || return 1
    [ "$(echo "$st" | awk '{print $2}')" = NP ]
}

set_password_in_terminal() {
    ui_info "Your Steam Deck user has no password yet, and installing DeckPad needs one.

A window will open and ask you to type a new password twice. Letters won't show while you type; that's normal.

Pick something you'll remember: SteamOS asks for it whenever you install system tools."
    if command -v konsole >/dev/null; then
        konsole --hide-menubar --hide-tabbar -e bash -c 'echo "Set a password for user $USER"; passwd; echo; read -rp "Press Enter to continue."'
    else
        passwd
    fi
}

get_password() {
    if have_no_password; then
        set_password_in_terminal
    fi
    local tries=0
    while [ $tries -lt 3 ]; do
        PW=$(ui_password "Enter your Steam Deck (sudo) password") || return 1
        if printf '%s\n' "$PW" | sudo -S -k -p '' true 2>/dev/null; then
            return 0
        fi
        tries=$((tries + 1))
        if [ $tries -lt 3 ]; then
            ui_error "That password didn't work. Try again."
        fi
    done
    if ui_question "The password was wrong 3 times.

Never set a password on this Deck, or forgot it? You can set a new one now." \
        "Set a password" "Cancel"; then
        set_password_in_terminal
        PW=$(ui_password "Enter the password you just set") || return 1
        printf '%s\n' "$PW" | sudo -S -k -p '' true 2>/dev/null && return 0
    fi
    return 1
}

as_root() {
    printf '%s\n' "$PW" | sudo -S -p '' "$@"
}

# ---------------------------------------------------------------- pieces

write_desktop_entry() {  # file name comment exec
    mkdir -p "$APPS"
    cat >"$APPS/$1" <<EOF
[Desktop Entry]
Type=Application
Name=$2
Comment=$3
Exec=$4
Icon=deckpad
Terminal=false
Categories=Game;
EOF
}

install_icon() {
    mkdir -p "$ICONS/scalable/apps" "$ICONS/256x256/apps"
    cp "$DEST/assets/icon.svg" "$ICONS/scalable/apps/deckpad.svg" 2>/dev/null
    cp "$DEST/assets/icon-256.png" "$ICONS/256x256/apps/deckpad.png" 2>/dev/null
    command -v gtk-update-icon-cache >/dev/null && [ -f "$ICONS/index.theme" ] &&
        gtk-update-icon-cache -q "$ICONS" 2>/dev/null
    return 0
}

remove_icon() {
    rm -f "$ICONS/scalable/apps/deckpad.svg" "$ICONS/256x256/apps/deckpad.png"
}

install_menu_entries() {
    install_icon
    write_desktop_entry deckpad-settings.desktop "DeckPad Settings" \
        "Choose how the Steam Deck connects to the PC" "bash \"$DEST/deckpad/setup.sh\" settings"
    write_desktop_entry deckpad-repair.desktop "DeckPad Repair" \
        "Set DeckPad up again (for example after a SteamOS update)" "bash \"$DEST/install.sh\""
    write_desktop_entry deckpad-update.desktop "DeckPad Update" \
        "Download and install the newest DeckPad" "bash \"$DEST/install.sh\" --download"
    write_desktop_entry deckpad-uninstall.desktop "DeckPad Uninstall" \
        "Remove DeckPad" "bash \"$DEST/deckpad/setup.sh\" uninstall"
    command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null
    return 0
}

steam_has_shortcut() {
    local f
    for f in "$HOME"/.steam/steam/userdata/*/config/shortcuts.vdf \
             "$HOME"/.local/share/Steam/userdata/*/config/shortcuts.vdf; do
        [ -f "$f" ] && grep -qaF "$LAUNCHER" "$f" && return 0
    done
    return 1
}

urlencode() {
    "$PYTHON" -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"
}

add_to_steam() {
    steam_has_shortcut && return 0
    if command -v steamos-add-to-steam >/dev/null; then
        steamos-add-to-steam "$LAUNCHER" >/dev/null 2>&1
    elif command -v steam >/dev/null; then
        touch /tmp/addnonsteamgamefile
        steam "steam://addnonsteamgame/$(urlencode "$LAUNCHER")" >/dev/null 2>&1 &
    fi
    local i
    for i in $(seq 1 20); do
        steam_has_shortcut && return 0
        sleep 0.5
    done
    return 1
}

ensure_default_options() {
    mkdir -p "$CONFIG_DIR"
    [ -f "$OPTIONS" ] || echo "--mode hid" >"$OPTIONS"
}

copy_files() {  # copy_files SOURCE
    local src
    src=$(cd "$1" && pwd)
    if [ "$src" != "$DEST" ]; then
        rm -rf "$DEST.new"
        mkdir -p "$DEST.new"
        cp -r "$src/install.sh" "$src/deckpad" "$DEST.new/" || return 1
        [ -d "$src/assets" ] && cp -r "$src/assets" "$DEST.new/"
        [ -f "$src/README.md" ] && cp "$src/README.md" "$DEST.new/"
        rm -rf "$DEST.new/deckpad/__pycache__"
        rm -rf "$DEST"
        mv "$DEST.new" "$DEST" || return 1
    fi
    cp "$DEST/deckpad/launch.sh" "$LAUNCHER" || return 1
    chmod +x "$LAUNCHER" "$DEST/install.sh" "$DEST"/deckpad/*.sh "$DEST/deckpad/deckpad.py"
}

# ---------------------------------------------------------------- commands

cmd_install() {
    local src=${1:-$HERE/..} repair=
    [ -f "$LAUNCHER" ] && repair=1
    if [ -z "$repair" ]; then
        ui_question "Install DeckPad?

DeckPad turns your Steam Deck into a wired USB gamepad for your PC. Nothing needs to be installed on the PC.

You'll be asked for your Steam Deck password once." "Install" "Cancel" || exit 0
    fi
    get_password || { ui_error "DeckPad was not installed (no password)."; exit 1; }

    copy_files "$src" || { ui_error "Could not copy DeckPad's files to $DEST."; exit 1; }
    ensure_default_options

    local out
    if ! out=$(ui_busy "Installing DeckPad..." as_root "$PYTHON" "$DEST/deckpad/deckpad.py" install); then
        local f; f=$(mktemp); printf '%s\n' "$out" >"$f"
        ui_text_file "Installation failed" "$f"; rm -f "$f"
        exit 1
    fi
    install_menu_entries

    local steam_msg
    if add_to_steam; then
        "$PYTHON" "$DEST/deckpad/steam_art.py" install "$LAUNCHER" "$DEST/assets" >/dev/null 2>&1
        steam_msg="DeckPad is in your Steam library (under Non-Steam)."
    else
        steam_msg="Add DeckPad to Steam yourself: in Steam choose Games > Add a Non-Steam Game to My Library > Browse, and pick:
$LAUNCHER"
    fi

    local check report=
    check=$(as_root "$PYTHON" "$DEST/deckpad/deckpad.py" check 2>&1)
    if ! printf '%s' "$check" | grep -q "Looks good"; then
        if printf '%s' "$check" | grep -q "USB Dual Role Device"; then
            report="

One more step: USB device mode is off in the Deck's BIOS.
  1. Power the Deck off.
  2. Hold Volume Up and press Power, choose Setup Utility.
  3. Advanced > USB Configuration > USB Dual Role Device: set it to DRD.
  4. Save and exit."
        else
            local f; f=$(mktemp); printf '%s\n' "$check" >"$f"
            ui_text_file "Setup check found a problem" "$f"; rm -f "$f"
        fi
    fi

    ui_info "DeckPad is $([ -n "$repair" ] && echo repaired || echo installed).

$steam_msg$report

To play: go to Game Mode, connect the Deck to the PC with a USB-C cable, and start DeckPad from your library. Quit it like a game when you're done.

Settings, Repair, Update and Uninstall are in the Desktop Mode application menu under DeckPad."
}

cmd_settings() {
    ensure_default_options
    if settings_dialog; then
        ui_info "Saved. If DeckPad is running, restart it to use the new settings."
    fi
}

cmd_uninstall() {
    ui_question "Remove DeckPad from this Steam Deck?" "Remove" "Cancel" || exit 0
    get_password || { ui_error "DeckPad was not removed (no password)."; exit 1; }
    as_root "$PYTHON" "$DEST/deckpad/deckpad.py" uninstall >/dev/null 2>&1 ||
        as_root "$PYTHON" "$HERE/deckpad.py" uninstall >/dev/null 2>&1
    "$PYTHON" "$DEST/deckpad/steam_art.py" remove "$LAUNCHER" >/dev/null 2>&1
    rm -f "$APPS"/deckpad-*.desktop
    remove_icon
    rm -rf "$CONFIG_DIR" "$HOME/.local/state/deckpad" "$HOME"/.local/state/deckpad*.log \
        "$HOME/.local/state/deckpad.started"
    rm -rf "$DEST"
    ui_info "DeckPad has been removed.

The DeckPad entry may still be in your Steam library: select it, then the gear icon > Manage > Remove non-Steam game from your library."
}

case "$1" in
    install) shift; cmd_install "$@" ;;
    settings) cmd_settings ;;
    uninstall) cmd_uninstall ;;
    *) echo "usage: $0 install SOURCE_DIR | settings | uninstall" >&2; exit 2 ;;
esac
