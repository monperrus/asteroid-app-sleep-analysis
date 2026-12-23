#!/bin/sh
# Main process for the persistent ten-hour sleep-recording systemd service.

set -eu

collector=/home/ceres/collect_sensors.py
recordings=/home/ceres/sleep-recordings
state=/home/ceres/.local/state/sleep-recorder
pid_file="$state/recording.pid"
duration_seconds=36000

user=ceres
install -d -o "$user" -g "$user" "$recordings" "$state"
umask 077

timestamp=$(date -u +%Y%m%dT%H%M%SZ)
output="$recordings/sleep-$timestamp.jsonl"
log="$recordings/sleep-$timestamp.log"
# The service runs as root (sleep-hal needs it); the recording is the user's.
install -o "$user" -g "$user" -m 600 /dev/null "$output"
install -o "$user" -g "$user" -m 600 /dev/null "$log"

collector_pid=
cleanup() {
    rm -f "$pid_file"
}
# A stop reaches the collector alone (KillMode=mixed): it then closes
# sleep-hal's stdin, and sleep-hal drains the FIFO (up to 20 s of samples)
# before it exits.
stop() {
    [ -n "$collector_pid" ] && kill -TERM "$collector_pid" 2>/dev/null
    [ -n "$collector_pid" ] && wait "$collector_pid"
    cleanup
    exit 0
}
trap cleanup EXIT
trap stop INT TERM

echo "$$" > "$pid_file"
# Continuous heart rate for a few nights (REM reference nights): the file
# holds how many are left, one is used up per recording, then it is removed.
heart_rate_period=300
nights_file="$state/continuous-hr-nights"
if [ -f "$nights_file" ]; then
    nights=$(cat "$nights_file")
    case "$nights" in ''|*[!0-9]*) nights=0 ;; esac
    if [ "$nights" -gt 0 ]; then heart_rate_period=0; fi
    if [ "$nights" -gt 1 ]; then echo $((nights - 1)) > "$nights_file"; else rm -f "$nights_file"; fi
fi
# 1 s accelerometer interval; one heart-rate reading every 300 s (the median
# of up to 15 s of readings, after the PPG's warm-up): continuous heart rate
# reports every 1-2 s and kept the watch awake all night (sleep-app.md).
# SLEEP_SOURCE=hal: sleep-hal batches the accelerometer in the sensor hub's
# FIFO so the watch sleeps between 20 s drains; sensorfwd is the fallback.
SLEEP_SOURCE=hal SLEEP_STATUS_FILE="$state/status" \
    python3 "$collector" "$output" "$duration_seconds" 1 "$heart_rate_period" >"$log" 2>&1 &
collector_pid=$!
wait "$collector_pid"
