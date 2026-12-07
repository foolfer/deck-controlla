# Deckrolla dialog helpers (sourced by setup.sh and install.sh).
# Uses zenity, else kdialog, else plain terminal prompts.

UI_TITLE="Deckrolla"

# Dialog texts use characters like ✓ and ·; zenity rejects them when the
# locale isn't UTF-8, so make sure it is.
case "$(locale charmap 2>/dev/null)" in
    UTF-8) ;;
    *) export LC_ALL=C.UTF-8 ;;
esac

ui_backend() {
    if [ -n "$DECKROLLA_UI" ]; then
        echo "$DECKROLLA_UI"
    elif [ -n "$DISPLAY$WAYLAND_DISPLAY" ] && command -v zenity >/dev/null; then
        echo zenity
    elif [ -n "$DISPLAY$WAYLAND_DISPLAY" ] && command -v kdialog >/dev/null; then
        echo kdialog
    else
        echo text
    fi
}

ui_info() {  # ui_info "text"
    case "$(ui_backend)" in
        zenity) zenity --info --title="$UI_TITLE" --width=460 --text="$1" 2>/dev/null ;;
        kdialog) kdialog --title "$UI_TITLE" --msgbox "$1" 2>/dev/null ;;
        *) printf '\n%s\n' "$1" ;;
    esac
}

ui_error() {
    case "$(ui_backend)" in
        zenity) zenity --error --title="$UI_TITLE" --width=460 --text="$1" 2>/dev/null ;;
        kdialog) kdialog --title "$UI_TITLE" --error "$1" 2>/dev/null ;;
        *) printf '\nERROR: %s\n' "$1" >&2 ;;
    esac
}

ui_question() {  # ui_question "text" ["Yes label" "No label"] -> exit 0 for yes
    local yes=${2:-Yes} no=${3:-No}
    case "$(ui_backend)" in
        zenity) zenity --question --title="$UI_TITLE" --width=460 --text="$1" \
                    --ok-label="$yes" --cancel-label="$no" 2>/dev/null ;;
        kdialog) kdialog --title "$UI_TITLE" --yes-label "$yes" --no-label "$no" \
                    --yesno "$1" 2>/dev/null ;;
        *) local a; printf '\n%s [%s/%s] ' "$1" "$yes" "$no"; read -r a
           case "$a" in "$yes"|y|Y|yes|Yes) return 0 ;; *) return 1 ;; esac ;;
    esac
}

ui_password() {  # ui_password "text" -> prints the password; fails on cancel
    case "$(ui_backend)" in
        zenity) zenity --password --title="$UI_TITLE: $1" 2>/dev/null ;;
        kdialog) kdialog --title "$UI_TITLE" --password "$1" 2>/dev/null ;;
        *) local p; printf '%s: ' "$1" >&2; read -rs p || return 1; echo >&2; printf '%s\n' "$p" ;;
    esac
}

ui_text_file() {  # ui_text_file "title" file
    case "$(ui_backend)" in
        zenity) zenity --text-info --title="$UI_TITLE: $1" --width=720 --height=480 \
                    --filename="$2" 2>/dev/null ;;
        kdialog) kdialog --title "$UI_TITLE: $1" --textbox "$2" 720 480 2>/dev/null ;;
        *) printf '\n== %s ==\n' "$1"; cat "$2" ;;
    esac
}

ui_choose() {  # ui_choose "question" "current" option... -> prints the chosen option
    local text=$1 current=$2; shift 2
    case "$(ui_backend)" in
        zenity)
            local args=() o
            for o in "$@"; do
                if [ "$o" = "$current" ]; then args+=(TRUE "$o"); else args+=(FALSE "$o"); fi
            done
            zenity --list --radiolist --hide-header --title="$UI_TITLE" --text="$text" \
                --width=520 --height=$((180 + 40 * $#)) --column="" --column="Option" \
                "${args[@]}" 2>/dev/null ;;
        kdialog)
            local args=() o i=0
            for o in "$@"; do
                i=$((i + 1))
                if [ "$o" = "$current" ]; then args+=("$o" "$o" on); else args+=("$o" "$o" off); fi
            done
            kdialog --title "$UI_TITLE" --radiolist "$text" "${args[@]}" 2>/dev/null ;;
        *)
            local o i=0 a
            printf '\n%s\n' "$text" >&2
            for o in "$@"; do i=$((i + 1)); printf '  %d) %s%s\n' "$i" "$o" \
                "$([ "$o" = "$current" ] && echo '  (current)')" >&2; done
            printf 'Choice [Enter keeps current]: ' >&2; read -r a
            if [ -z "$a" ]; then printf '%s\n' "$current"; return 0; fi
            i=0; for o in "$@"; do i=$((i + 1)); [ "$i" = "$a" ] && { printf '%s\n' "$o"; return 0; }; done
            return 1 ;;
    esac
}

# ui_busy "text" command... : run a command while showing a busy indicator
ui_busy() {
    local text=$1; shift
    if [ "$(ui_backend)" = zenity ]; then
        local log rc
        log=$(mktemp)
        ( "$@" >"$log" 2>&1; echo $? >"$log.rc" ) &
        local pid=$!
        ( while kill -0 "$pid" 2>/dev/null; do echo "# $text"; sleep 0.5; done ) |
            zenity --progress --pulsate --auto-close --no-cancel --title="$UI_TITLE" \
                --width=420 --text="$text" 2>/dev/null
        wait "$pid"
        rc=$(cat "$log.rc" 2>/dev/null || echo 1)
        cat "$log"
        rm -f "$log" "$log.rc"
        return "$rc"
    else
        echo "$text" >&2
        "$@"
    fi
}
