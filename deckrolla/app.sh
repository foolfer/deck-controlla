# Deckrolla window for Game Mode (zenity, touch-operated).
#
# Sourced by the launcher, which provides:
#   svc_start    ask the service to start the gamepad (with saved settings)
#   svc_stop     stop it
#   svc_running  is the gamepad running?
# The gamepad keeps sending the Deck's controls to the PC while this window
# is open: it is driven by touch, so no buttons are taken away from the PC.

STATUS_FILE="${STATUS_FILE:-/run/deckrolla/status}"
# Our icon once the installer has put it in place; a stock one otherwise.
# zenity 4 takes a file path, which works even when the icon theme cache
# doesn't know our icon yet; zenity 3 only takes a name.
APP_ICON_DIR="$HOME/.local/share/icons/hicolor"
if [ -f "$APP_ICON_DIR/scalable/apps/deckrolla.svg" ]; then APP_ICON=deckrolla; else APP_ICON=input-gaming; fi
APP_ICON_FILE="$APP_ICON"
[ -f "$APP_ICON_DIR/256x256/apps/deckrolla.png" ] && APP_ICON_FILE="$APP_ICON_DIR/256x256/apps/deckrolla.png"
# zenity 4 calls the dialog icon option --icon, zenity 3 --icon-name; older
# versions may lack --switch (no OK/Cancel buttons). Use what this one has.
ZENITY_OPTS=()
_zenity_help=$(zenity --help-question 2>&1)
case "$_zenity_help" in *--switch*) ZENITY_OPTS+=(--switch) ;; esac
case "$_zenity_help" in
    *--icon=*) ZENITY_OPTS+=(--icon="$APP_ICON_FILE") ;;
    *--icon-name=*) ZENITY_OPTS+=(--icon-name="$APP_ICON") ;;
esac
unset _zenity_help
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
  4. Save and exit, then start Deckrolla again." ;;
                    kernel)
                        title="⚠  This mode isn't available on this SteamOS"
                        body="Open <b>Settings</b> and switch <b>Connect as</b> to the other option, then tap <b>Try again</b>." ;;
                    *)
                        title="⚠  Deckrolla couldn't start"
                        body="$(esc "$(st message)")

Tap <b>Troubleshoot</b> for help." ;;
                esac ;;
            *)
                title="Deckrolla is stopped"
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
                            body="Your PC sees Deckrolla, but <b>no controls are reaching it</b> from the Deck.
Tap <b>Troubleshoot</b> to fix it."
                        elif [ "$(mode_desc)" = "Generic gamepad" ]; then
                            body="Your PC sees a <b>gamepad</b>. Use it with Steam on the PC, which translates it for any game."
                        else
                            body="Your PC sees an <b>Xbox 360 controller</b>."
                        fi ;;
                    suspended)
                        title="PC is asleep"
                        body="Wake the PC up; Deckrolla reconnects by itself." ;;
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

$(dim "Mode: $(mode_desc)")$(newer=$(update_available) && printf '\n%s' "$(dim "Deckrolla $newer is available: run Deckrolla Update in Desktop Mode.")")
$(dim "$([ "$MAIN_KIND" = running ] && echo "Your buttons and sticks go to the PC while this screen is open. Tap Screen off to play in the dark. ")Tap the buttons below.")"
}

# show_main: shows the main screen, redrawing it when the status changes.
# Prints the tapped button's label.
show_main() {  # prints the tapped button, "Quit", or WINDOW_FAILED
    local out pid text started rc
    out=$(mktemp)
    while true; do
        render_main
        text=$MAIN_TEXT
        local buttons=()
        if [ "$MAIN_KIND" = running ]; then
            buttons=(--extra-button="Screen off" --extra-button="Test controls"
                     --extra-button="Troubleshoot" --extra-button="Settings"
                     --extra-button="Stop Deckrolla")
        else
            buttons=(--extra-button="Try again" --extra-button="Troubleshoot"
                     --extra-button="Settings" --extra-button="Quit")
            [ "$(st state)" != error ] && buttons[0]=--extra-button="Start"
        fi
        started=$(date +%s)
        zenity --question "${ZENITY_OPTS[@]}" --title="Deckrolla" --width=$APP_W --height=$APP_H \
            --text="$text" "${buttons[@]}" >"$out" 2>>"$LAUNCH_LOG" &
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
            rc=$?
            local choice
            choice=$(head -n1 "$out")
            rm -f "$out"
            # Gone within seconds without a tap: the window couldn't open.
            if [ -z "$choice" ] && [ $(( $(date +%s) - started )) -lt 3 ]; then
                echo "window: zenity exited with $rc after $(( $(date +%s) - started ))s without a tap" >>"$LAUNCH_LOG"
                echo WINDOW_FAILED
                return
            fi
            # No label: the window was closed some other way; treat it as Quit.
            printf '%s\n' "${choice:-Quit}"
            return
        fi
    done
}

screen_test_controls() {
    if ! svc_running; then
        ui_info "Start Deckrolla first, then test the controls."
        return
    fi
    # The controller picture; if it can't open (no X11/cairo), the text view.
    if command -v python3 >/dev/null && [ -f "$DECKROLLA_DIR/tester.py" ] \
            && python3 "$DECKROLLA_DIR/tester.py" --parent "$$" 2>>"$LAUNCH_LOG"; then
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
    } | zenity --progress --no-cancel --title="Deckrolla: Test controls" --width=900 \
        --text="Press buttons and move the sticks." 2>/dev/null
    return 0
}

# Screen off: a black window, and the service turns the backlight down
# while $REQ_DIR/dark exists. A tap anywhere brings the screen back.
screen_off() {
    : >"$REQ_DIR/dark"
    python3 "$DECKROLLA_DIR/tester.py" --blank --parent "$$" 2>>"$LAUNCH_LOG"
    local rc=$?
    rm -f "$REQ_DIR/dark"
    [ $rc = 0 ] || ui_info "The screen can't be turned off here."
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

# ---------------------------------------------------------------- checks

# Is a kernel module there? (cached: the checks redraw every second)
declare -A KMOD_CACHE
kmod_ok() {
    local m=$1 rel
    if [ -z "${KMOD_CACHE[$m]}" ]; then
        rel=$(uname -r)
        if [ -d "/sys/module/$m" ] || grep -q "/$m\.ko" "/lib/modules/$rel/modules.builtin" 2>/dev/null \
                || [ -n "$(find "/lib/modules/$rel" -name "$m.ko*" -print -quit 2>/dev/null)" ]; then
            KMOD_CACHE[$m]=yes
        else
            KMOD_CACHE[$m]=no
        fi
    fi
    [ "${KMOD_CACHE[$m]}" = yes ]
}

# Gadgets other programs (DeckJoy) left on the USB port: "name name"
other_gadgets_bound() {
    local g out=
    for g in /sys/kernel/config/usb_gadget/*; do
        [ -d "$g" ] && [ "${g##*/}" != deckrolla ] && [ -n "$(cat "$g/UDC" 2>/dev/null)" ] &&
            out="$out ${g##*/}"
    done
    echo "${out# }"
}

# ---------------------------------------------------------------- updates

UPDATE_FILE="$REQ_DIR/latest-version"
DECKROLLA_RAW="https://raw.githubusercontent.com/${DECKROLLA_REPO:-foolfer/deck-controlla}/${DECKROLLA_REF:-main}"

local_version() {
    sed -n 's/^VERSION = "\(.*\)"/\1/p' "$DECKROLLA_DIR/deckrolla.py" 2>/dev/null | head -n1
}

# Looks up the newest version in the background, at most every 6 hours.
update_check_start() {
    [ -n "$DECKROLLA_NO_UPDATE_CHECK" ] && return
    if [ -f "$UPDATE_FILE" ] && [ -z "$(find "$UPDATE_FILE" -mmin +360 2>/dev/null)" ]; then
        return
    fi
    (
        v=$(curl -fsS --max-time 8 "$DECKROLLA_RAW/deckrolla/deckrolla.py" 2>/dev/null |
            sed -n 's/^VERSION = "\(.*\)"/\1/p' | head -n1)
        printf '%s\n' "$v" >"$UPDATE_FILE.tmp" && mv -f "$UPDATE_FILE.tmp" "$UPDATE_FILE"
    ) >/dev/null 2>&1 &
}

# Prints the newer version if there is one.
update_available() {
    local mine latest
    mine=$(local_version)
    latest=$(head -n1 "$UPDATE_FILE" 2>/dev/null)
    [ -n "$mine" ] && [ -n "$latest" ] && [ "$mine" != "$latest" ] || return 1
    [ "$(printf '%s\n%s\n' "$mine" "$latest" | sort -V | tail -n1)" = "$latest" ] || return 1
    echo "$latest"
}

render_troubleshoot() {
    local link udc input_seen no_input delivered running mode others released
    link=$(st link); input_seen=$(st input_seen); no_input=$(st no_input)
    delivered=$(st delivered)
    udc=$(ls /sys/class/udc 2>/dev/null | head -n1)
    svc_running && running=1
    opt_load
    mode=$OPT_MODE
    [ -n "$running" ] && [ -n "$(st mode)" ] && [ "$(st mode)" != auto ] && mode=$(st mode)

    if [ -f /etc/deckrolla/deckrolla.py ] && systemctl is-active --quiet deckrolla.path; then
        check_line ok "Deckrolla is installed"
    else
        check_line bad "Deckrolla's system part is missing" \
            "In Desktop Mode, open the application menu and run <b>Deckrolla Repair</b>."
    fi

    local need=usb_f_hid label="Generic gamepad"
    [ "$mode" = xinput ] && need=usb_f_fs label="Xbox 360 controller"
    if [ -n "$running" ] && [ "$(st state)" = running ]; then
        check_line ok "SteamOS supports this mode ($label)"
    elif [ ! -d "/lib/modules/$(uname -r)" ]; then
        :  # can't tell from here; Deckrolla reports it when it starts
    elif ! kmod_ok libcomposite; then
        check_line bad "This SteamOS has no USB gadget support" \
            "A SteamOS update removed it. Tap <b>Report a problem</b>."
    elif ! kmod_ok "$need"; then
        check_line bad "This SteamOS can't connect as: $label" \
            "Open <b>Settings</b> and switch <b>Connect as</b> to the other option."
    else
        check_line ok "SteamOS supports this mode ($label)"
    fi

    if [ -n "$udc" ]; then
        check_line ok "USB device mode is on"
    elif [ "$(st error)" = bios ] || [ -z "$running" ]; then
        check_line bad "USB device mode is off" \
            "BIOS: hold Volume Up + Power → Setup Utility → Advanced → USB Configuration → USB Dual Role Device → <b>DRD</b>."
    else
        check_line wait "USB device mode" "Checked when Deckrolla starts."
    fi

    released=$(st released)
    if [ -n "$running" ] && [ -n "$released" ]; then
        check_line ok "Freed the USB port from another program (${released//,/, })" \
            "Probably left behind by DeckJoy. Nothing to do."
    elif [ -z "$running" ] && others=$(other_gadgets_bound) && [ -n "$others" ]; then
        check_line warn "Another program holds the USB port ($others)" \
            "Probably DeckJoy. Deckrolla frees it when it starts."
    fi

    if [ -z "$running" ]; then
        check_line wait "Connection to the PC" "Deckrolla isn't running. Tap Back, then Start."
    else
        case "$link" in
            configured)
                local speed poll
                speed=$(st speed); poll=$(st poll_ms)
                if [ "$poll" = 1 ]; then
                    check_line ok "Connected to the PC, which reads the controls every 1 ms"
                elif [ -n "$poll" ]; then
                    check_line warn "Connected, but slowly: the PC reads the controls every $poll ms" \
                        "Use a USB port on the back of the PC (not a hub or the front panel) and a USB 2.0 or newer data cable."
                else
                    check_line ok "Connected to the PC${speed:+ ($speed)}"
                fi ;;
            addressed) check_line warn "The PC found Deckrolla but didn't accept it" \
                "Open <b>Settings</b> and switch <b>Connect as</b> to the other option." ;;
            attached|powered|default) check_line wait "Connecting to the PC…" ;;
            suspended) check_line warn "The PC is asleep" "Wake it up." ;;
            *) check_line bad "No PC detected on the cable" \
                "Use a cable that carries data (charge-only cables don't work), try another USB port on the PC (back ports are best), and plug it firmly into the Deck." ;;
        esac

        if [ "$input_seen" = 1 ]; then
            check_line ok "The Deck's controls reach Deckrolla"
        elif [ "$no_input" = 1 ]; then
            check_line bad "The Deck's controls don't reach Deckrolla" \
                "Press the Steam button → Controller settings for Deckrolla → choose the <b>Gamepad</b> layout."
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

    local stuck
    stuck=$(st trig_stuck)
    if [ -n "$running" ] && [ -n "$stuck" ]; then
        check_line warn "${stuck//,/ and } read as pressed even when released" \
            "Check Deckrolla's controller layout in Steam (Steam button → Controller settings)."
    elif [ "$mode" = hid ]; then
        check_line ok "L2 / R2: $([ "$OPT_INVERT" = 1 ] && echo flipped || echo normal)" \
            "If the PC sees them pressed when you let go (braking accelerates), tap <b>Flip L2 / R2</b>."
    fi

    if [ "$mode" = xinput ] && [ -n "$running" ]; then
        if [ "$(st rumble_on)" = 0 ]; then
            check_line wait "Vibration is off" "Turn it on in <b>Settings</b>."
        elif [ "$(st pc_rumble)" = 1 ]; then
            check_line ok "The PC sends vibration"
        else
            check_line wait "Vibration from the PC" \
                "Arrives when a game rumbles. <b>Test vibration</b> checks the Deck's side."
        fi
    fi

    local newer mine
    mine=$(local_version)
    if newer=$(update_available); then
        check_line warn "Deckrolla $newer is available (you have $mine)" \
            "In Desktop Mode, open the application menu and run <b>Deckrolla Update</b>."
    elif [ -n "$(head -n1 "$UPDATE_FILE" 2>/dev/null)" ]; then
        check_line ok "Deckrolla $mine is up to date"
    fi
}

# The full report, saved as Deckrolla-report.txt on the desktop.
REPORT_FILE="$HOME/Desktop/Deckrolla-report.txt"
[ -d "$HOME/Desktop" ] || REPORT_FILE="$HOME/Deckrolla-report.txt"

report_header() {
    echo "Deckrolla $(local_version)"
    echo "SteamOS: $(sed -n 's/^VERSION_ID=//p' /etc/os-release 2>/dev/null | tr -d '"') $(sed -n 's/^BUILD_ID=//p' /etc/os-release 2>/dev/null | tr -d '"'), kernel $(uname -r)"
    echo "Settings: $(head -n1 "$OPTIONS_FILE" 2>/dev/null)"
}

# Troubleshoot results without markup: one line per check.
report_checks() {
    render_troubleshoot | sed 's/<[^>]*>//g; s/&lt;/</g; s/&gt;/>/g; s/&amp;/\&/g' |
        grep -v '^ *$' | grep -v '^     ' | sed 's/^\(.\)  /\1 /; s/^…/-/'
}

save_report() {  # writes the full report; quiet unless asked to tell
    local f=$REPORT_FILE
    {
        echo "Deckrolla report, $(date)"
        report_header
        echo "USB controllers: $(ls /sys/class/udc 2>/dev/null | tr '\n' ' ')"
        for r in /sys/class/usb_role/*/role; do [ -f "$r" ] && echo "USB role $r: $(cat "$r")"; done
        echo "Service: path=$(systemctl is-active deckrolla.path 2>&1) service=$(systemctl is-active deckrolla.service 2>&1)"
        echo; echo "== Checks"; report_checks
        echo; echo "== status"; cat "$STATUS_FILE" 2>/dev/null
        echo; echo "== Deckrolla log"; cat /run/deckrolla/deckrolla.log 2>/dev/null || cat "$LOG" 2>/dev/null
        echo; echo "== launcher log"; cat "$STATE/deckrolla-launch.log" 2>/dev/null
    } >"$f" 2>&1
    [ "$1" = quiet ] && return
    ui_info "Saved a report to <b>$(esc "${f#"$HOME"/}")</b> in your home folder.

Attach it when asking for help. You'll find it on the desktop in Desktop Mode."
}

# Report a problem: saves the full report, then shows a QR code that opens
# a GitHub issue with a short version filled in (scanned with a phone).
report_problem() {
    save_report quiet
    local short
    short=$(mktemp)
    {
        report_header
        echo "Mode: $(st mode), link: $(st link) $(st speed), state: $(st state) $(st error)"
        echo
        report_checks
        echo
        echo "== Launcher"
        grep -m1 '^zenity ' "$STATE/deckrolla-launch.log" 2>/dev/null
        grep -i 'window:\|zenity\|gtk\|gdk\|option\|error\|cannot\|failed' "$STATE/deckrolla-launch.log" 2>/dev/null |
            grep -v 'skipping destruction\|wrong ELF class\|^zenity [0-9]' | cut -c1-160 | tail -n 10
        echo
        echo "== Log"
        { cat /run/deckrolla/deckrolla.log 2>/dev/null || cat "$LOG" 2>/dev/null; } | tail -n 40
    } >"$short" 2>/dev/null
    if ! python3 "$DECKROLLA_DIR/tester.py" --report "$short" \
            --repo "${DECKROLLA_REPO:-foolfer/deck-controlla}" --parent "$$" 2>>"$LAUNCH_LOG"; then
        save_report
    fi
    rm -f "$short"
}

troubleshoot_text() {
    printf '%s\n\n<span size="large">%s</span>' "$(big "Troubleshoot")" "$(render_troubleshoot)"
}

flip_triggers() {
    opt_load
    if [ "$OPT_INVERT" = 1 ]; then OPT_INVERT=0; else OPT_INVERT=1; fi
    opt_save
    busy_restart
}

test_vibration() {
    local before result i
    before=$(st rumble_test)
    : >"$REQ_DIR/rumble-test"
    for i in $(seq 1 20); do
        result=$(st rumble_test)
        [ "$result" != "$before" ] && break
        sleep 0.2
    done
    rm -f "$REQ_DIR/rumble-test"
    case "${result#*:}" in
        ok) ui_info "The Deck should have vibrated just now.

If it did, the Deck's side works: when a PC game rumbles, the Deck vibrates too. If it didn't, check that vibration is turned on for controllers in the Deck's settings." ;;
        nopad) ui_info "Deckrolla hasn't found the Deck's controls yet. Press a button, then try again." ;;
        unsupported) ui_info "Steam's virtual controller doesn't accept vibration right now. Try restarting Deckrolla." ;;
        *) ui_info "The vibration test didn't run. Make sure Deckrolla is running, then try again." ;;
    esac
}

screen_troubleshoot() {
    local out pid text choice buttons
    update_check_start
    while true; do
        text=$(troubleshoot_text)
        buttons=(--extra-button="Restart Deckrolla")
        opt_load
        if svc_running && [ "$(st mode)" = xinput ]; then
            buttons+=(--extra-button="Test vibration")
        elif [ "$OPT_MODE" = hid ]; then
            buttons+=(--extra-button="Flip L2 / R2")
        fi
        buttons+=(--extra-button="Report a problem" --extra-button="Back")
        out=$(mktemp)
        zenity --question "${ZENITY_OPTS[@]}" --title="Deckrolla: Troubleshoot" \
            --width=$APP_W --height=$APP_H --text="$text" "${buttons[@]}" >"$out" 2>/dev/null &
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
            "Restart Deckrolla") busy_restart ;;
            "Flip L2 / R2") flip_triggers ;;
            "Test vibration") test_vibration ;;
            "Report a problem") report_problem ;;
            *) return ;;
        esac
    done
}

busy_restart() {
    ( svc_stop; svc_start ) &
    local pid=$!
    ( while kill -0 $pid 2>/dev/null; do echo "# Restarting Deckrolla…"; sleep 0.3; done ) |
        zenity --progress --pulsate --auto-close --no-cancel --title="Deckrolla" \
            --width=480 --text="Restarting Deckrolla…" 2>/dev/null
    wait $pid 2>/dev/null
}

screen_settings() {
    if settings_dialog; then
        svc_running && busy_restart
    fi
}

# The window can't be shown: keep the gamepad running without it until the
# game is closed in Steam (or the service stops by itself).
run_without_window() {
    echo "window: couldn't open the Deckrolla window; showing the simple screen instead" >>"$LAUNCH_LOG"
    # Steam only passes the controls to a game that shows a window, so show
    # the simple screen (drawn without GTK) while the gamepad runs.
    python3 "$DECKROLLA_DIR/tester.py" --status "$STATUS_FILE" --dark-file "$REQ_DIR/dark" \
        --parent "$$" 2>>"$LAUNCH_LOG"
    echo "window: simple screen exited with $?" >>"$LAUNCH_LOG"
    while [ -e "$REQ" ]; do sleep 1; done
}

app_main() {
    local choice failures=0
    update_check_start
    while true; do
        choice=$(show_main)
        if [ "$choice" = WINDOW_FAILED ]; then
            failures=$((failures + 1))
            if [ "$failures" -ge 2 ]; then
                run_without_window
                return 0
            fi
            sleep 1
            continue
        fi
        failures=0
        case "$choice" in
            "Screen off") screen_off ;;
            "Test controls") screen_test_controls ;;
            "Troubleshoot") screen_troubleshoot ;;
            "Settings") screen_settings ;;
            "Start"|"Try again") busy_restart ;;
            "Stop Deckrolla") svc_stop ;;
            *) return 0 ;;  # Quit
        esac
    done
}
