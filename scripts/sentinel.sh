#!/usr/bin/env bash
# Sentinel launcher for Linux/macOS/Git-Bash.
#   ./scripts/sentinel.sh            start dashboard (creates .venv on first run)
#   ./scripts/sentinel.sh --cli      terminal report
#   ./scripts/sentinel.sh --dry-run  never terminate anything
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "${EUID:-$(id -u)}" -eq 0 && " $* " != *" --allow-root "* ]]; then
  echo "Do not run Sentinel as root; it could terminate system services." >&2
  exit 1
fi

PY="$(command -v python3 || command -v python || true)"
[[ -n "$PY" ]] || { echo "Python 3 is required." >&2; exit 1; }

# Newer distros block system-wide pip installs, so use a virtualenv.
if [[ ! -x .venv/bin/python ]]; then
  echo "Creating virtualenv (.venv) ..."
  "$PY" -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

# No desktop session (SSH / server): do not try to open a browser.
extra=()
if [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then extra+=(--no-browser); fi

exec .venv/bin/python -m sentinel "${extra[@]}" "$@"
