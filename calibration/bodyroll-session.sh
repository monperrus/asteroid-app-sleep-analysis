#!/bin/sh
# bodyroll-session: a guided recording in bed, to tell body rolls from arm moves
# and to judge the raw pulse signal. Root, on the watch; started by the
# "Body roll" tile (bodyroll.path). The watch leads with vibrations:
#
#   3 short   session starts: lie on your back, watch on the usual wrist
#   (still, 2 min)
#   1 long    body rolls: at each short buzz, roll your whole body over
#   2 long    arm moves: at each short buzz, move only that arm elsewhere
#   1 long    lie still again (1 min)
#   3 short   finished
#
# usage: bodyroll-session [STILL_S MOVES GAP_S LAST_STILL_S]   (120 10 15 60)
# Output, in /home/ceres/bodyroll: <stamp>.txt (hal-probe values: 0 accelerometer,
# 5 gyroscope, 25 raw pulse, 21 heart rate) and <stamp>.events (boottime s, cue).
set -eu
still=${1:-120} moves=${2:-10} gap=${3:-15} last=${4:-60}
out=/home/ceres/bodyroll
motor=/sys/class/timed_output/vibrator/enable
lock=bodyroll
probe=/usr/local/bin/hal-probe

[ -d /run/bodyroll.lock ] && exit 0
systemctl is-active --quiet sleep-recorder.service && exit 1
mkdir /run/bodyroll.lock
restore=
probe_pid=
finish() {
    # Nothing here may end the cleanup early: systemd may have killed the probe already.
    set +e
    echo $lock > /sys/power/wake_unlock
    rmdir /run/bodyroll.lock
    if [ -n "$probe_pid" ]; then kill "$probe_pid" 2>/dev/null; fi
    if [ -n "$restore" ]; then systemctl start sensorfwd.service; fi
    chown -R ceres:ceres "$out"
}
trap finish EXIT
trap 'exit 1' INT TERM

total=$((still + 2 * moves * gap + last + 40))
# Timed: an aborted session cannot keep the watch awake.
echo "$lock $(((total + 60)))000000000" > /sys/power/wake_lock
if systemctl is-active --quiet sensorfwd.service; then restore=1; systemctl stop sensorfwd.service; fi

mkdir -p "$out"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
buzz() { echo "$1" > $motor; }
cue() { read -r up _ < /proc/uptime; echo "$up $1" >> "$out/$stamp.events"; }
short3() { for _ in 1 2 3; do buzz 150; sleep 0.4; done; }

$probe values $total 0:40 5:40 25:10 21:1000 > "$out/$stamp.txt" 2>&1 &
probe_pid=$!
cue start; short3
sleep 15
cue still; sleep "$still"
phase() { # NAME LONG_BUZZES
    i=0
    while [ $i -lt "$2" ]; do buzz 900; sleep 1.4; i=$((i + 1)); done
    cue "$1-begin"; sleep 5
    i=0
    while [ $i -lt "$moves" ]; do buzz 250; cue "$1"; sleep "$gap"; i=$((i + 1)); done
}
phase body 1
phase arm 2
buzz 900; cue still; sleep "$last"
cue end; short3
wait "$probe_pid" || true
probe_pid=
