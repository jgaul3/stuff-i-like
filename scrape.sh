#!/usr/bin/env bash
# Scrape liked tweets for a given X/Twitter username.
# Usage: ./scrape.sh <username>
set -euo pipefail

cd "$(dirname "$0")"

if [ -z "${1:-}" ]; then
    echo "usage: $0 <username>" >&2
    echo "example: $0 jon_doe" >&2
    exit 1
fi

if [ ! -f cookies.txt ]; then
    echo "error: cookies.txt missing. See README.md for export instructions." >&2
    exit 1
fi

USER="$1"
shift

uv run gallery-dl \
    --config gallery-dl.conf \
    "$@" \
    "https://x.com/${USER}/likes"
