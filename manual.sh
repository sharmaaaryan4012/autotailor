#!/bin/bash
set -e

# Navigate to project root
cd "$(dirname "$0")"

# Usage: ./manual.sh [input_file] [extra flags, e.g. --dry-run --no-discord]
INPUT_FILE="manual_input.txt"
if [ -n "$1" ] && [ "${1#-}" = "$1" ]; then
    INPUT_FILE="$1"
    shift
fi

if [ "$1" = "--list" ]; then
    PYTHON_BIN=".venv/bin/python"; [ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
    exec "$PYTHON_BIN" -m src.manual --list
fi

if [ ! -f "$INPUT_FILE" ]; then
    echo "[AutoTailor] Error: Input file '$INPUT_FILE' not found."
    echo "Creating a template '$INPUT_FILE' for you..."
    cp manual_input.example.txt "$INPUT_FILE"
    echo "Template created at '$INPUT_FILE'. Paste your job description and re-run ./manual.sh"
    exit 1
fi

echo "[AutoTailor] Processing manual job from '$INPUT_FILE'..."

PYTHON_BIN=".venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

"$PYTHON_BIN" -m src.manual --from-file "$INPUT_FILE" "$@"
