#!/bin/sh
# sleep-control — apply a start/stop command written by the Sleep app.
#
# Run as root by sleep-control.path when the app writes its command file: a
# QML app cannot spawn a process or start a system unit, but it can write a
# file. One word and a unix timestamp: `start 1797830000`.
set -u

file=${SLEEP_COMMAND_FILE:-/home/ceres/.local/state/sleep-recorder/command}
[ -f "$file" ] || exit 0

read -r command stamp _rest < "$file" || exit 0

now=$(date +%s)
case "${stamp:-}" in ''|*[!0-9]*) exit 0 ;; esac
# A command file left from an earlier session must not start a recording when
# the path unit arms itself at boot.
[ $((now - stamp)) -le 60 ] || exit 0

case "$command" in
    start) exec systemctl --no-block start sleep-recorder.service ;;
    stop)  exec systemctl --no-block stop sleep-recorder.service ;;
    *)     exit 0 ;;
esac
