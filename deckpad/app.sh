# DeckPad window for Game Mode (zenity, touch-operated).
#
# Sourced by the launcher, which provides:
#   svc_start    ask the service to start the gamepad (with saved settings)
#   svc_stop     stop it
#   svc_running  is the gamepad running?
# The gamepad keeps sending the Deck's controls to the PC while this window
# is open: it is driven by touch, so no buttons are taken away from the PC.

STATUS_FILE="${STATUS_FILE:-/run/deckpad/status}"
# Our icon once the installer has put it in place; a stock one otherwise.
if [ -f "$HOME/.local/share/icons/hicolor/scalable/apps/deckpad.svg" ]; then APP_ICON=deckpad; else APP_ICON=input-gaming; fi
APP_W=1200
APP_H=760

st() {  # st KEY -> value from the service's status file
    sed -n "s/^$1=//p" "$STATUS_FILE" 2>/dev/null | head -n1
}

esc() {  # escape text for Pango markup
    local s=$1
    s=${s//&/&amp;}; s=${s//</&lt;}; s=${s//>/&gt;}
    printf '%s' "$s"
}

big() { printf '<span size="xx-large" weight="bold">%s</span>' "$1"; }
dim() { printf '<span foreground="#8a8f98">%s</span>' "$1"; }

mode_desc() {
    opt_load
    if [ "$(st mode)" = xinput ] || { [ -z "$(st mode)" ] && [ "$OPT_MODE" = xinput ]; }; then
        echo "Xbox 360 controller"
    else
        echo "Generic gamepad"
    fi
}

# render_main: sets MAIN_TEXT and MAIN_KIND (running | stopped)
render_main() {
    local state link title body
    state=$(st state)
    link=$(st link)
    # Status left over from an earlier session: we're still starting.
    if [ -n "$REQ" ] && [ -e "$REQ" ] && [ "$STATUS_FILE" -ot "$REQ" ]; then
        state=starting link=
    fi
    MAIN_KIND=running
    if ! svc_running; then
        MAIN_KIND=stopped
        case "$state" in
            error)
                case "$(st error)" in
                    bios)
                        title="⚠  USB device mode is off"
                        body="Turn it on once in the Deck's BIOS:
  1. Power the Deck off.
  2. Hold <b>Volume Up</b> and press <b>Power</b>, choose <b>Setup Utility</b>.
  3. <b>Advanced → USB Configuration → USB Dual Role Device</b>: set <b>DRD</b>.
  4. Save and exit, then start DeckPad again." ;;
                    kernel)
                        title="⚠  This mode isn't available on this SteamOS"
                        body="Open <b>Settings</b> and switch <b>Connect as</b> to the other option, then tap <b>Try again</b>." ;;
                    *)
                        title="⚠  DeckPad couldn't start"
                        body="$(esc "$(st message)")

Tap <b>Troubleshoot</b> for help." ;;
                esac ;;
            *)
                title="DeckPad is stopped"
                body="Tap <b>Start</b> to use your Deck as a gamepad again." ;;
        esac
    else
        case "$state" in
            ""|starting)
                title="Starting…"
                body="Setting up the USB connection." ;;
            *)
                case "$link" in
                    configured)
                        title="✓  Connected"
                        if [ "$(st no_input)" = 1 ]; then
                            body="Your PC sees DeckPad, but <b>no controls are reaching it</b> from the Deck.
Tap <b>Troubleshoot</b> to fix it."
                        elif [ "$(mode_desc)" = "Generic gamepad" ]; then
                            body="Your PC sees a <b>gamepad</b>. Use it with Steam on the PC, which translates it for any game."
                        else
                            body="Your PC sees an <b>Xbox 360 controller</b>."
                        fi ;;
                    suspended)
                        title="PC is asleep"
                        body="Wake the PC up; DeckPad reconnects by itself." ;;
                    attached|powered|default|addressed)
                        title="Connecting to your PC…"
                        body="If this takes more than a few seconds, tap <b>Troubleshoot</b>." ;;
                    *)
                        title="Plug the Deck into your PC"
                        body="Use a USB-C cable that carries data (not a charge-only cable).
A USB port on the back of the PC works best." ;;
                esac ;;
        esac
    fi
    MAIN_TEXT="$(big "$title")

<span size='large'>$body</span>

$(dim "Mode: $(mode_desc)")
$(dim "$([ "$MAIN_KIND" = running ] && echo "Your buttons and sticks go to the PC while this screen is open. ")Tap the buttons below.")"
}

# show_main: shows the main screen, redrawing it when the status changes.
# Prints the tapped button's label.
show_main() {
    local out pid text
    out=$(mktemp)
    while true; do
        render_main
        text=$MAIN_TEXT
        local buttons=()
        if [ "$MAIN_KIND" = running ]; then
            buttons=(--extra-button="Test controls" --extra-button="Troubleshoot"
                     --extra-button="Settings" --extra-button="Stop DeckPad")
        else
            buttons=(--extra-button="Try again" --extra-button="Troubleshoot"
                     --extra-button="Settings" --extra-button="Quit")
            [ "$(st state)" != error ] && buttons[0]=--extra-button="Start"
        fi
        zenity --question --switch --icon="$APP_ICON" --title="DeckPad" --width=$APP_W --height=$APP_H \
            --text="$text" "${buttons[@]}" >"$out" 2>/dev/null &
        pid=$!
        while kill -0 "$pid" 2>/dev/null; do
            sleep 0.5
            render_main
            if [ "$MAIN_TEXT" != "$text" ]; then
                kill "$pid" 2>/dev/null
                wait "$pid" 2>/dev/null
                pid=
                break
            fi
        done
        if [ -n "$pid" ]; then
            wait "$pid" 2>/dev/null
            local choice
            choice=$(head -n1 "$out")
            rm -f "$out"
            # No label: the window was closed some other way; treat it as Quit.
            printf '%s\n' "${choice:-Quit}"
            return
        fi
    done
}

screen_test_controls() {
    if ! svc_running; then
        ui_info "Start DeckPad first, then test the controls."
        return
    fi
    # The controller picture; if it can't open (no X11/cairo), the text view.
    if command -v python3 >/dev/null && [ -f "$DECKPAD_DIR/tester.py" ] \
            && python3 "$DECKPAD_DIR/tester.py" --parent "$$" 2>>"$LAUNCH_LOG"; then
        return 0
    fi
    # A progress window is the only zenity window whose text can change
    # live; it is set to 100% so its OK button is enabled to close it.
    {
        echo 100
        while true; do
            local input
            input=$(st input)
            [ -n "$input" ] || input="Buttons: none"
            printf '# Press buttons and move the sticks; they are also sent to the PC.\\n\\n%s\n' \
                "${input// | /\\n}" || break
            sleep 0.1
        done
    } | zenity --progress --no-cancel --title="DeckPad: Test controls" --width=900 \
        --text="Press buttons and move the sticks." 2>/dev/null
    return 0
}

check_line() {  # check_line ok|bad|warn|wait "title" "detail"
    local mark
    case "$1" in
        ok) mark='<span foreground="#3fb950">✓</span>' ;;
        bad) mark='<span foreground="#f85149">✗</span>' ;;
        warn) mark='<span foreground="#d29922">!</span>' ;;
        *) mark='<span foreground="#8a8f98">…</span>' ;;
    esac
    printf '%s  <b>%s</b>\n' "$mark" "$2"
    [ -n "$3" ] && printf '     %s\n' "$3"
    printf '\n'
}

render_troubleshoot() {
    local link udc input_seen no_input delivered running
    link=$(st link); input_seen=$(st input_seen); no_input=$(st no_input)
    delivered=$(st delivered)
    udc=$(ls /sys/class/udc 2>/dev/null | head -n1)
    svc_running && running=1

    if [ -f /etc/deckpad/deckpad.py ] && systemctl is-active --quiet deckpad.path; then
        check_line ok "DeckPad is installed"
    else
        check_line bad "DeckPad's system part is missing" \
            "In Desktop Mode, open the application menu and run <b>DeckPad Repair</b>."
    fi

    if [ -n "$udc" ]; then
        check_line ok "USB device mode is on"
    elif [ "$(st error)" = bios ] || [ -z "$running" ]; then
        check_line bad "USB device mode is off" \
            "BIOS: hold Volume Up + Power → Setup Utility → Advanced → USB Configuration → USB Dual Role Device → <b>DRD</b>."
    else
        check_line wait "USB device mode" "Checked when DeckPad starts."
    fi

    if [ -z "$running" ]; then
        check_line wait "Connection to the PC" "DeckPad isn't running. Tap Back, then Start."
    else
        case "$link" in
            configured) check_line ok "Connected to the PC" ;;
            addressed) check_line warn "The PC found DeckPad but didn't accept it" \
                "Open <b>Settings</b> and switch <b>Connect as</b> to the other option." ;;
            attached|powered|default) check_line wait "Connecting to the PC…" ;;
            suspended) check_line warn "The PC is asleep" "Wake it up." ;;
            *) check_line bad "No PC detected on the cable" \
                "Use a cable that carries data (charge-only cables don't work), try another USB port on the PC (back ports are best), and plug it firmly into the Deck." ;;
        esac

        if [ "$input_seen" = 1 ]; then
            check_line ok "The Deck's controls reach DeckPad"
        elif [ "$no_input" = 1 ]; then
            check_line bad "The Deck's controls don't reach DeckPad" \
                "Press the Steam button → Controller settings for DeckPad → choose the <b>Gamepad</b> layout."
        else
            check_line wait "The Deck's controls" "Press any button to check."
        fi

        if [ "$link" = configured ] && [ "$input_seen" = 1 ]; then
            if [ "$delivered" = 1 ]; then
                check_line ok "The PC is reading the controls"
            else
                check_line warn "The PC isn't reading the controls yet" \
                    "Open a game or controller test on the PC. If nothing reacts, switch <b>Connect as</b> in <b>Settings</b>."
            fi
        fi
    fi
}

save_report() {
    local dir="$HOME/Desktop" f
    [ -d "$dir" ] || dir=$HOME
    f="$dir/DeckPad-report.txt"
    {
        echo "DeckPad report, $(date)"
        echo "Version: $(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$DECKPAD_DIR/deckpad.py" 2>/dev/null)"
        echo "SteamOS: $(sed -n 's/^PRETTY_NAME=//p; s/^VERSION_ID=//p' /etc/os-release 2>/dev/null | tr '\n' ' ')"
        echo "Kernel: $(uname -r)"
        echo "Settings: $(head -n1 "$OPTIONS_FILE" 2>/dev/null)"
        echo "USB controllers: $(ls /sys/class/udc 2>/dev/null | tr '\n' ' ')"
        for r in /sys/class/usb_role/*/role; do [ -f "$r" ] && echo "USB role $r: $(cat "$r")"; done
        echo "Service: path=$(systemctl is-active deckpad.path 2>&1) service=$(systemctl is-active deckpad.service 2>&1)"
        echo
        echo "== status"; cat "$STATUS_FILE" 2>/dev/null
        echo; echo "== DeckPad log"; cat /run/deckpad/deckpad.log 2>/dev/null || cat "$LOG" 2>/dev/null
        echo; echo "== launcher log"; cat "$LAUNCH_LOG" 2>/dev/null
    } >"$f" 2>&1
    ui_info "Saved a report to <b>$(esc "${f#"$HOME"/}")</b> in your home folder.

Attach it when asking for help. You'll find it on the desktop in Desktop Mode."
}

troubleshoot_text() {
    printf '%s\n\n<span size="large">%s</span>' "$(big "Troubleshoot")" "$(render_troubleshoot)"
}

screen_troubleshoot() {
    local out pid text choice
    while true; do
        text=$(troubleshoot_text)
        out=$(mktemp)
        zenity --question --switch --icon="$APP_ICON" --title="DeckPad: Troubleshoot" \
            --width=$APP_W --height=$APP_H --text="$text" \
            --extra-button="Restart DeckPad" --extra-button="Save report" \
            --extra-button="Back" >"$out" 2>/dev/null &
        pid=$!
        # redraw when the checks change (e.g. the cable gets plugged in)
        while kill -0 "$pid" 2>/dev/null; do
            sleep 1
            if [ "$(troubleshoot_text)" != "$text" ]; then
                kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; pid=; break
            fi
        done
        [ -z "$pid" ] && { rm -f "$out"; continue; }
        wait "$pid" 2>/dev/null
        choice=$(head -n1 "$out"); rm -f "$out"
        case "$choice" in
            "Restart DeckPad") busy_restart ;;
            "Save report") save_report ;;
            *) return ;;
        esac
    done
}

busy_restart() {
    ( svc_stop; svc_start ) &
    local pid=$!
    ( while kill -0 $pid 2>/dev/null; do echo "# Restarting DeckPad…"; sleep 0.3; done ) |
        zenity --progress --pulsate --auto-close --no-cancel --title="DeckPad" \
            --width=480 --text="Restarting DeckPad…" 2>/dev/null
    wait $pid 2>/dev/null
}

screen_settings() {
    if settings_dialog; then
        svc_running && busy_restart
    fi
}

app_main() {
    local choice
    while true; do
        choice=$(show_main)
        case "$choice" in
            "Test controls") screen_test_controls ;;
            "Troubleshoot") screen_troubleshoot ;;
            "Settings") screen_settings ;;
            "Start"|"Try again") busy_restart ;;
            "Stop DeckPad") svc_stop ;;
            *) return 0 ;;  # Quit
        esac
    done
}
