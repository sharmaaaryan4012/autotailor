#!/bin/bash
# AutoTailor automated job watcher.
# launchd runs this with no arguments at 10:00 and 22:00 every day (see docs/automation.md).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

PYTHON_BIN="$SCRIPT_DIR/.venv/bin/python"
[ -f "$PYTHON_BIN" ] || PYTHON_BIN="python3"
LOG="$SCRIPT_DIR/data/cron.log"
PLIST="$HOME/Library/LaunchAgents/com.aaryan.autotailor.plist"

usage() {
    cat <<'HELP'
AutoTailor watcher: finds new jobs, tailors a resume for each, posts them to Discord.

Usage: ./run.sh [command] [options]

Commands
  (none)            Normal scheduled run (7 resumes max), output appended to data/cron.log
  live              Same run, but printed to this terminal as well as the log
  status            Show the launchd schedule and the last run's summary
  logs              Follow data/cron.log (Ctrl-C to stop)
  help              Show this menu

Options (passed through to src.main)
  --dry-run         Scrape and filter only: no Gemini, no PDFs, no Discord, no state saved
  --limit N         Look at most N new listings (default 75)
  --max-delivered N Stop after N resumes (default 7)
  --source NAME     One feed only: simplify, speedyapply_ai, zapply_ds, smartrecruiters, raydar

Examples
  ./run.sh live --dry-run          see what the next run would pick up
  ./run.sh live --source simplify  real run against one feed, watching the output
  ./run.sh status

Schedule: every day at 10:00 and 22:00 (max 14 resumes a day).
Resume-only runs for a single job: ./manual.sh help
HELP
}

summary() {
    echo "Schedule:"
    if launchctl print "gui/$(id -u)/com.aaryan.autotailor" >/dev/null 2>&1; then
        /usr/libexec/PlistBuddy -c "Print :StartCalendarInterval" "$PLIST" 2>/dev/null \
            | awk '/Hour/{h=$3} /Minute/{m=$3} /}/{if(h!=""){printf "  every day at %02d:%02d\n", h, m; h=""}}'
    else
        echo "  NOT LOADED. Load it with: launchctl bootstrap gui/$(id -u) $PLIST"
    fi
    echo
    if [ -f "$LOG" ]; then
        echo "Last run:"
        start=$(grep -n "Pipeline starting" "$LOG" | tail -1 | cut -d: -f1)
        if [ -n "$start" ]; then
            tail -n +"$start" "$LOG" | grep -E "Pipeline starting|Run complete|: +[0-9]+$|ERROR" | sed 's/^[0-9-]* [0-9:,]* \[[A-Z]*\] main: */  /'
        fi
    else
        echo "No log yet at data/cron.log"
    fi
}

case "$1" in
    help|-h|--help) usage; exit 0 ;;
    status) summary; exit 0 ;;
    logs) touch "$LOG"; exec tail -f "$LOG" ;;
    live) shift; caffeinate -dimsu "$PYTHON_BIN" -m src.main --limit 75 --max-delivered 7 "$@" 2>&1 | tee -a "$LOG"; exit "${PIPESTATUS[0]}" ;;
esac

caffeinate -dimsu "$PYTHON_BIN" -m src.main --limit 75 --max-delivered 7 "$@" >> "$LOG" 2>&1
