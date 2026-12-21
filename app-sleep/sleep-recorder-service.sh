#!/bin/sh
# Main process for the persistent ten-hour sleep-recording systemd service.

set -eu

collector=/home/ceres/collect_sensors.py
recordings=/home/ceres/sleep-recordings
state=/home/ceres/.local/state/sleep-recorder
pid_file="$state/recording.pid"
duration_seconds=36000

mkdir -p "$recordings" "$state"
umask 077

timestamp=$(date -u +%Y%m%dT%H%M%SZ)
output="$recordings/sleep-$timestamp.jsonl"
log="$recordings/sleep-$timestamp.log"

cleanup() {
    rm -f "$pid_file"
}
stop() {
    cleanup
    exit 0
}
trap cleanup EXIT
trap stop INT TERM

echo "$$" > "$pid_file"
# 1 s accelerometer interval; one heart-rate reading every 300 s (the median
# of up to 15 s of readings, after the PPG's warm-up): continuous heart rate
# reports every 1-2 s and kept the watch awake all night (sleep-app.md).
SLEEP_STATUS_FILE="$state/status" \
    python3 "$collector" "$output" "$duration_seconds" 1 300 >"$log" 2>&1
