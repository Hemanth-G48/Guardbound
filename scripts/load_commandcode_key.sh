#!/usr/bin/env bash
#
# Load a stored CommandCode Provider API key into the current shell.
#
# This script MUST be sourced so the export reaches the calling shell:
#   . scripts/load_commandcode_key.sh
#
# It prints only the key length, never the key itself.

# shellcheck disable=SC2128
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    echo "This script must be sourced, not executed:" >&2
    echo "  . scripts/load_commandcode_key.sh" >&2
    exit 2
fi

destination="${COMMANDCODE_KEY_FILE:-${HOME}/.commandcode/provider_api_key}"

if [[ "${1:-}" == "--unset" ]]; then
    unset COMMANDCODE_API_KEY
    echo "CommandCode API key removed from the current shell."
    return 0
fi

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
    echo "Usage: . scripts/load_commandcode_key.sh [--unset]"
    return 0
fi

if [[ ! -f "$destination" ]]; then
    echo "Key file not found: $destination" >&2
    echo "Run scripts/set_commandcode_key.sh first." >&2
    return 1
fi

key="$(tr -d '\r\n' < "$destination")"
if [[ -z "$key" ]]; then
    echo "The key file is empty: $destination" >&2
    unset key
    return 1
fi

export COMMANDCODE_API_KEY="$key"
echo "Loaded CommandCode API key: present (len=${#key})"
unset key
