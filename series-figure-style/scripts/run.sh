#!/usr/bin/env bash
# Thin wrapper so the runner can call the skill without knowing which Python
# interpreter name the image uses. All arguments are forwarded to serieskit.py.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    exec "$candidate" "$HERE/serieskit.py" "$@"
  fi
done
echo "series-figure-style: no python3/python found in PATH" >&2
exit 127
