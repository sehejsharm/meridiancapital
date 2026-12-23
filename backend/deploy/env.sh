# shellcheck shell=bash
# Reads the settings file the way systemd does: KEY=value lines, as data. Sourced, a passphrase with a space, a "$" or
# an "&" in it was run as a command, and what bash could not run it printed on the screen.
#
#   source "$(dirname "${BASH_SOURCE[0]}")/env.sh"; load_settings /etc/meridian/meridian.env

load_settings() {
    local line key val quote
    while IFS= read -r line || [[ -n "$line" ]]; do
        [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=[[:space:]]*(.*)$ ]] || continue    # blank, or a comment
        key="${BASH_REMATCH[1]}"
        val="${BASH_REMATCH[2]}"
        val="${val%"${val##*[![:space:]]}"}"
        quote="${val:0:1}"
        if [[ ${#val} -ge 2 && ( "$quote" == "'" || "$quote" == '"' ) && "${val: -1}" == "$quote" ]]; then
            val="${val:1:${#val}-2}"
        fi
        export "$key=$val"
    done < "$1"
}
