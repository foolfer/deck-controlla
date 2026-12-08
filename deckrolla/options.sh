# Deckrolla settings: load/save ~/.config/deckrolla/options and the settings
# screen. Sourced after ui.sh by setup.sh and app.sh.

OPTIONS_FILE="${OPTIONS_FILE:-$HOME/.config/deckrolla/options}"

L_MODE_HID="Generic gamepad (works with Steam on the PC)"
L_MODE_XBOX="Xbox 360 controller (experimental)"

opt_load() {
    local o=" $(head -n1 "$OPTIONS_FILE" 2>/dev/null) "
    OPT_MODE=hid OPT_INVERT=0 OPT_SWAP=0 OPT_RUMBLE=1 OPT_DEADZONE=0
    case "$o" in *" --mode xinput "*|*" --mode auto "*) OPT_MODE=xinput ;; esac
    case "$o" in *" --invert-triggers "*) OPT_INVERT=1 ;; esac
    case "$o" in *" --swap-xy "*) OPT_SWAP=1 ;; esac
    case "$o" in *" --no-rumble "*) OPT_RUMBLE=0 ;; esac
    case "$o" in *" --deadzone "*)
        OPT_DEADZONE=$(printf '%s' "$o" | sed -n 's/.* --deadzone \([0-9][0-9]*\) .*/\1/p')
        [ -n "$OPT_DEADZONE" ] || OPT_DEADZONE=0 ;;
    esac
}

opt_line() {
    local line="--mode $OPT_MODE"
    [ "$OPT_SWAP" = 1 ] && line="$line --swap-xy"
    [ "$OPT_MODE" = hid ] && [ "$OPT_INVERT" = 1 ] && line="$line --invert-triggers"
    [ "$OPT_MODE" = xinput ] && [ "$OPT_RUMBLE" = 0 ] && line="$line --no-rumble"
    [ "${OPT_DEADZONE:-0}" != 0 ] && line="$line --deadzone $OPT_DEADZONE"
    echo "$line"
}

opt_save() {
    mkdir -p "$(dirname "$OPTIONS_FILE")"
    opt_line >"$OPTIONS_FILE"
}

opt_mode_label() {
    if [ "$OPT_MODE" = xinput ]; then echo "$L_MODE_XBOX"; else echo "$L_MODE_HID"; fi
}

DEADZONES="Off 5% 10% 15% 20% 25%"

opt_deadzone_label() {
    if [ "${OPT_DEADZONE:-0}" = 0 ]; then echo Off; else echo "$OPT_DEADZONE%"; fi
}

# _combo CURRENT OTHER... -> "CURRENT|OTHER..." (zenity preselects the first)
_combo() {
    local cur=$1 out=$1 v; shift
    for v in "$@"; do [ "$v" != "$cur" ] && out="$out|$v"; done
    echo "$out"
}

# settings_dialog: shows the settings screen. Returns 0 if something changed.
settings_dialog() {
    opt_load
    local before mode invert swap rumble deadzone
    before=$(opt_line)
    mode=$(opt_mode_label)
    invert=$([ "$OPT_INVERT" = 1 ] && echo Flipped || echo Normal)
    swap=$([ "$OPT_SWAP" = 1 ] && echo Swapped || echo Normal)
    rumble=$([ "$OPT_RUMBLE" = 1 ] && echo On || echo Off)
    deadzone=$(opt_deadzone_label)

    if [ "$(ui_backend)" = zenity ]; then
        local out
        out=$(zenity --forms --title="Deckrolla Settings" --width=640 \
            --text="Tap Save to apply the changes." \
            --add-combo="Connect as" --combo-values="$(_combo "$mode" "$L_MODE_HID" "$L_MODE_XBOX")" \
            --add-combo="L2 / R2 triggers" --combo-values="$(_combo "$invert" Normal Flipped)" \
            --add-combo="X / Y buttons" --combo-values="$(_combo "$swap" Normal Swapped)" \
            --add-combo="Vibration (Xbox mode)" --combo-values="$(_combo "$rumble" On Off)" \
            --add-combo="Stick dead zone" --combo-values="$(_combo "$deadzone" $DEADZONES)" \
            --ok-label="Save" --cancel-label="Cancel" 2>/dev/null) || return 1
        IFS='|' read -r mode invert swap rumble deadzone <<<"$out"
        # An untouched combo can come back empty; keep the current value then.
        [ -n "$mode" ] || mode=$(opt_mode_label)
    else
        mode=$(ui_choose "How should the Deck show up on the PC?" "$mode" \
            "$L_MODE_HID" "$L_MODE_XBOX") || return 1
        invert=$(ui_choose "L2 / R2 triggers (choose Flipped if braking accelerates):" \
            "$invert" Normal Flipped) || return 1
        swap=$(ui_choose "X / Y buttons:" "$swap" Normal Swapped) || return 1
        rumble=$(ui_choose "Vibration (Xbox mode):" "$rumble" On Off) || return 1
        deadzone=$(ui_choose "Stick dead zone (raise it if a stick drifts when you let go):" \
            "$deadzone" $DEADZONES) || return 1
    fi
    [ "$mode" = "$L_MODE_XBOX" ] && OPT_MODE=xinput || OPT_MODE=hid
    case "$invert" in Flipped) OPT_INVERT=1 ;; Normal) OPT_INVERT=0 ;; esac
    case "$swap" in Swapped) OPT_SWAP=1 ;; Normal) OPT_SWAP=0 ;; esac
    case "$rumble" in Off) OPT_RUMBLE=0 ;; On) OPT_RUMBLE=1 ;; esac
    case "$deadzone" in Off) OPT_DEADZONE=0 ;; [0-9]*%) OPT_DEADZONE=${deadzone%\%} ;; esac
    opt_save
    [ "$(opt_line)" != "$before" ]
}
