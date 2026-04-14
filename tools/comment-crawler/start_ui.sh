#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
PY_EXE="$ROOT_DIR/.runtime/python/python.exe"

if [[ ! -f "$PY_EXE" ]]; then
  echo "Python runtime not found: $PY_EXE"
  echo "Run setup.ps1 in PowerShell first."
  exit 1
fi

export UI_HOST="${UI_HOST:-127.0.0.1}"
export UI_PORT="${UI_PORT:-8787}"

cmd.exe /c start "Weibo Crawler UI" "http://${UI_HOST}:${UI_PORT}" >/dev/null 2>&1 || true
"$PY_EXE" "$ROOT_DIR/ui_server.py"

