#!/usr/bin/env bash
# Usage: run_digests.sh arxiv|aiml
set -euo pipefail

PYTHON=/opt/homebrew/anaconda3/bin/python3
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Each script logs its own run (newest-first) to logs/<name>/YYYYMM.log via digest_logging.py.
case "${1:-}" in
  arxiv)
    exec "$PYTHON" "$SCRIPT_DIR/arxiv_digest.py"
    ;;
  aiml)
    exec "$PYTHON" "$SCRIPT_DIR/aiml_digest.py"
    ;;
  email)
    exec "$PYTHON" "$SCRIPT_DIR/send_digest.py"
    ;;
  *)
    echo "Usage: $0 arxiv|aiml|email" >&2
    exit 1
    ;;
esac
