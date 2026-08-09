#!/usr/bin/env bash
# Usage: run_digests.sh arxiv|aiml
set -euo pipefail

PYTHON=/opt/homebrew/anaconda3/bin/python3
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$HOME/Documents/Daily/logs"
mkdir -p "$LOG_DIR"

case "${1:-}" in
  arxiv)
    LOG="$LOG_DIR/arxiv_digest.log"
    exec "$PYTHON" "$SCRIPT_DIR/arxiv_digest.py" >> "$LOG" 2>&1
    ;;
  aiml)
    LOG="$LOG_DIR/aiml_digest.log"
    exec "$PYTHON" "$SCRIPT_DIR/aiml_digest.py" >> "$LOG" 2>&1
    ;;
  email)
    LOG="$LOG_DIR/email_digest.log"
    exec "$PYTHON" "$SCRIPT_DIR/send_digest.py" >> "$LOG" 2>&1
    ;;
  *)
    echo "Usage: $0 arxiv|aiml|email" >&2
    exit 1
    ;;
esac
