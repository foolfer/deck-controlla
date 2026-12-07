#!/bin/bash
# Deckrolla setup: install / settings / uninstall, with dialogs.
#   setup.sh install SOURCE_DIR   install or repair from an unpacked copy
#   setup.sh settings             choose how Deckrolla connects
#   setup.sh uninstall            remove Deckrolla
# Normally started from "Install Deckrolla" or the Deckrolla entries in the
# Desktop Mode application menu, not by hand.

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=ui.sh
. "$HERE/ui.sh"
# shellcheck source=options.sh
. "$HERE/options.sh"

DEST="${DECKROLLA_HOME:-$HOME/.local/share/deckrolla}"
CONFIG_DIR="$HOME/.config/deckrolla"
OPTIONS="$CONFIG_DIR/options"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor"
LAUNCHER="$DEST/Deckrolla"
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
    ui_info "Your Steam Deck user has no password yet, and installing Deckrolla needs one.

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
Icon=deckrolla
Terminal=false
Categories=Game;
EOF
}

install_icon() {
    mkdir -p "$ICONS/scalable/apps" "$ICONS/256x256/apps"
    cp "$DEST/assets/icon.svg" "$ICONS/scalable/apps/deckrolla.svg" 2>/dev/null
    cp "$DEST/assets/icon-256.png" "$ICONS/256x256/apps/deckrolla.png" 2>/dev/null
    command -v gtk-update-icon-cache >/dev/null && [ -f "$ICONS/index.theme" ] &&
        gtk-update-icon-cache -q "$ICONS" 2>/dev/null
    return 0
}

remove_icon() {
    rm -f "$ICONS/scalable/apps/deckrolla.svg" "$ICONS/256x256/apps/deckrolla.png"
}

install_menu_entries() {
    install_icon
    write_desktop_entry deckrolla-settings.desktop "Deckrolla Settings" \
        "Choose how the Steam Deck connects to the PC" "bash \"$DEST/deckrolla/setup.sh\" settings"
    write_desktop_entry deckrolla-repair.desktop "Deckrolla Repair" \
        "Set Deckrolla up again (for example after a SteamOS update)" "bash \"$DEST/install.sh\""
    write_desktop_entry deckrolla-update.desktop "Deckrolla Update" \
        "Download and install the newest Deckrolla" "bash \"$DEST/install.sh\" --download"
    write_desktop_entry deckrolla-report.desktop "Deckrolla Report a problem" \
        "Send a problem report from your phone (shows a QR code)" "\"$LAUNCHER\" report"
    write_desktop_entry deckrolla-uninstall.desktop "Deckrolla Uninstall" \
        "Remove Deckrolla" "bash \"$DEST/deckrolla/setup.sh\" uninstall"
    command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null
    return 0
}

steam_has_shortcut() {  # steam_has_shortcut [LAUNCHER]
    local f target=${1:-$LAUNCHER}
    for f in "$HOME"/.steam/steam/userdata/*/config/shortcuts.vdf \
             "$HOME"/.local/share/Steam/userdata/*/config/shortcuts.vdf; do
        [ -f "$f" ] && grep -qaF "$target" "$f" && return 0
    done
    return 1
}

# Deckrolla was called DeckPad up to version 1.8. Moves its settings over and
# removes its files; sets LEGACY_SHORTCUT if its Steam entry is still there.
LEGACY=deck""pad
LEGACY_LAUNCHER="$HOME/.local/share/$LEGACY/Deck""Pad"
LEGACY_SHORTCUT=
migrate_legacy() {
    local old_options="$HOME/.config/$LEGACY/options"
    if [ -f "$old_options" ] && [ ! -f "$OPTIONS" ]; then
        mkdir -p "$CONFIG_DIR" && cp "$old_options" "$OPTIONS"
    fi
    if steam_has_shortcut "$LEGACY_LAUNCHER"; then
        LEGACY_SHORTCUT=1
        [ -f "$HOME/.local/share/$LEGACY/$LEGACY/steam_art.py" ] &&
            "$PYTHON" "$HOME/.local/share/$LEGACY/$LEGACY/steam_art.py" remove "$LEGACY_LAUNCHER" >/dev/null 2>&1
    fi
    rm -rf "$HOME/.config/$LEGACY" "$HOME/.local/share/$LEGACY" "$HOME/.local/state/$LEGACY" \
        "$HOME/.local/state/$LEGACY".log "$HOME/.local/state/$LEGACY"-launch.log \
        "$HOME/.local/state/$LEGACY".started
    rm -f "$APPS/$LEGACY"-*.desktop "$ICONS/scalable/apps/$LEGACY.svg" "$ICONS/256x256/apps/$LEGACY.png"
    return 0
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
        cp -r "$src/install.sh" "$src/deckrolla" "$DEST.new/" || return 1
        [ -d "$src/assets" ] && cp -r "$src/assets" "$DEST.new/"
        [ -f "$src/README.md" ] && cp "$src/README.md" "$DEST.new/"
        rm -rf "$DEST.new/deckrolla/__pycache__"
        rm -rf "$DEST"
        mv "$DEST.new" "$DEST" || return 1
    fi
    # Forget the last update check, so the new version isn't compared with
    # what was newest before it.
    rm -f "$HOME/.local/state/deckrolla/latest-version"
    cp "$DEST/deckrolla/launch.sh" "$LAUNCHER" || return 1
    chmod +x "$LAUNCHER" "$DEST/install.sh" "$DEST"/deckrolla/*.sh "$DEST/deckrolla/deckrolla.py"
}

# ---------------------------------------------------------------- commands

cmd_install() {
    local src=${1:-$HERE/..} repair=
    [ -f "$LAUNCHER" ] && repair=1
    if [ -z "$repair" ]; then
        ui_question "Install Deckrolla?

Deckrolla turns your Steam Deck into a wired USB gamepad for your PC. Nothing needs to be installed on the PC.

You'll be asked for your Steam Deck password once." "Install" "Cancel" || exit 0
    fi
    get_password || { ui_error "Deckrolla was not installed (no password)."; exit 1; }

    copy_files "$src" || { ui_error "Could not copy Deckrolla's files to $DEST."; exit 1; }
    migrate_legacy
    ensure_default_options

    local out
    if ! out=$(ui_busy "Installing Deckrolla..." as_root "$PYTHON" "$DEST/deckrolla/deckrolla.py" install); then
        local f; f=$(mktemp); printf '%s\n' "$out" >"$f"
        ui_text_file "Installation failed" "$f"; rm -f "$f"
        exit 1
    fi
    install_menu_entries

    local steam_msg
    if add_to_steam; then
        "$PYTHON" "$DEST/deckrolla/steam_art.py" install "$LAUNCHER" "$DEST/assets" >/dev/null 2>&1
        steam_msg="Deckrolla is in your Steam library (under Non-Steam)."
    else
        steam_msg="Add Deckrolla to Steam yourself: in Steam choose Games > Add a Non-Steam Game to My Library > Browse, and pick:
$LAUNCHER"
    fi

    local check report=
    check=$(as_root "$PYTHON" "$DEST/deckrolla/deckrolla.py" check 2>&1)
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

    ui_info "Deckrolla is $([ -n "$repair" ] && echo repaired || echo installed).

$steam_msg$report$([ -n "$LEGACY_SHORTCUT" ] && printf '\n\n%s' "DeckPad is now called Deckrolla. The old DeckPad entry in your Steam library no longer works: select it, then the gear icon > Manage > Remove non-Steam game.")

To play: go to Game Mode, connect the Deck to the PC with a USB-C cable, and start Deckrolla from your library. Quit it like a game when you're done.

Settings, Repair, Update and Uninstall are in the Desktop Mode application menu under Deckrolla."
}

cmd_settings() {
    ensure_default_options
    if settings_dialog; then
        ui_info "Saved. If Deckrolla is running, restart it to use the new settings."
    fi
}

cmd_uninstall() {
    ui_question "Remove Deckrolla from this Steam Deck?" "Remove" "Cancel" || exit 0
    get_password || { ui_error "Deckrolla was not removed (no password)."; exit 1; }
    as_root "$PYTHON" "$DEST/deckrolla/deckrolla.py" uninstall >/dev/null 2>&1 ||
        as_root "$PYTHON" "$HERE/deckrolla.py" uninstall >/dev/null 2>&1
    "$PYTHON" "$DEST/deckrolla/steam_art.py" remove "$LAUNCHER" >/dev/null 2>&1
    rm -f "$APPS"/deckrolla-*.desktop
    remove_icon
    rm -rf "$CONFIG_DIR" "$HOME/.local/state/deckrolla" "$HOME"/.local/state/deckrolla*.log \
        "$HOME/.local/state/deckrolla.started"
    rm -rf "$DEST"
    ui_info "Deckrolla has been removed.

The Deckrolla entry may still be in your Steam library: select it, then the gear icon > Manage > Remove non-Steam game from your library."
}

case "$1" in
    install) shift; cmd_install "$@" ;;
    settings) cmd_settings ;;
    uninstall) cmd_uninstall ;;
    *) echo "usage: $0 install SOURCE_DIR | settings | uninstall" >&2; exit 2 ;;
esac
