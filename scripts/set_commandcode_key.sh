#!/usr/bin/env bash
#
# Securely store a CommandCode Provider API key for the current user.
#
# The key is read without echo (or from --from-file), written to an owner-only
# file (mode 600) outside the repository by default, and never printed.
#
# Usage:
#   bash scripts/set_commandcode_key.sh
#   bash scripts/set_commandcode_key.sh --from-file /secure/key.txt --force
#   bash scripts/set_commandcode_key.sh --destination ~/.config/commandcode/key
#
# The key is NOT exported to the parent shell. Load it with:
#   . scripts/load_commandcode_key.sh

set -euo pipefail

usage() {
    cat <<'EOF'
Usage: set_commandcode_key.sh [options]

Options:
  --destination PATH   Key file path (default: ~/.commandcode/provider_api_key)
  --from-file PATH     Read the key from PATH instead of prompting
  --force              Replace an existing destination
  -h, --help           Show this help

The key is never echoed. The destination is written with mode 600.
EOF
}

destination="${COMMANDCODE_KEY_FILE:-${HOME}/.commandcode/provider_api_key}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
key_file=""
force=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --destination)
            [[ $# -ge 2 ]] || { echo "--destination requires a value" >&2; exit 2; }
            destination="$2"
            shift 2
            ;;
        --from-file)
            [[ $# -ge 2 ]] || { echo "--from-file requires a value" >&2; exit 2; }
            key_file="$2"
            shift 2
            ;;
        --force)
            force=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ -e "$destination" && "$force" -ne 1 ]]; then
    echo "Key file already exists: $destination (use --force to replace)" >&2
    exit 1
fi

key=""
tmp=""
cleanup() {
    if [[ -n "$tmp" && -e "$tmp" ]]; then
        rm -f -- "$tmp"
    fi
    unset key
}
trap cleanup EXIT

if [[ -n "$key_file" ]]; then
    if [[ ! -f "$key_file" ]]; then
        echo "Key file not found: $key_file" >&2
        exit 1
    fi
    key="$(tr -d '\r\n' < "$key_file")"
else
    if [[ -t 0 ]]; then
        printf 'CommandCode API key: ' >&2
        IFS= read -rs key
        printf '\n' >&2
    else
        IFS= read -r key || true
    fi
fi

# Reject whitespace-only or embedded-newline input without printing the value.
if [[ -z "${key//[[:space:]]/}" ]]; then
    echo "The key is empty." >&2
    exit 1
fi
if (( ${#key} < 8 )); then
    echo "The key is too short to be a valid credential." >&2
    exit 1
fi

destination_dir="$(dirname -- "$destination")"
mkdir -p -- "$destination_dir"
umask 077
tmp="$(mktemp "${destination}.XXXXXX")"
printf '%s' "$key" > "$tmp"
chmod 600 -- "$tmp"
mv -f -- "$tmp" "$destination"
tmp=""
chmod 600 -- "$destination"

echo "Stored CommandCode API key: present (len=${#key})"
echo "Location: $destination (mode 600)"
echo "Load it in this shell with:"
echo "  . \"$script_dir/load_commandcode_key.sh\""
