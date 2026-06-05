#!/bin/bash
# Wrapper script to run the scraper with xvfb and proper logging
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$SCRIPT_DIR/data/logs"
mkdir -p "$LOG_DIR"

# Clean up stale locks BEFORE starting
rm -f /tmp/.X*-lock 2>/dev/null
rm -f "$SCRIPT_DIR/data/browser_profile/SingletonLock" 2>/dev/null
rm -f "$SCRIPT_DIR/data/browser_profile/SingletonSocket" 2>/dev/null
rm -f "$SCRIPT_DIR/data/browser_profile/SingletonCookie" 2>/dev/null
pkill -9 -f chromium 2>/dev/null || true
pkill -9 Xvfb 2>/dev/null || true
sleep 1

exec xvfb-run --auto-servernum --server-args="-screen 0 1920x1080x24" \
    "$SCRIPT_DIR/venv/bin/python" -u "$SCRIPT_DIR/scraper.py" "$@" \
    >>"$LOG_DIR/scraper_stderr.log" 2>&1
