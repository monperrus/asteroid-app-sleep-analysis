#!/bin/sh
# sleep-modem-off — switch the modem off before a recording (root).
#
# The modem subsystem serves LTE and, as the audio DSP, sound: LTE and
# watch-audio are both stopped, and not restored after (sound comes up on
# demand, LTE is started by hand). An alarm that rings during the night still
# starts sound. Always exits 0: a modem that stays on must not cost the
# recording; it is reported in the journal instead.
#
# Off does not undo what a start leaves behind: the watch may go on drawing
# ~20 mA until a reboot (watch repo, battery-fixes.md, fixes 6 & 7).
set -u

state_file=${SLEEP_MODEM_STATE:-/sys/bus/msm_subsys/devices/subsys2/state}
audio_down=${SLEEP_AUDIO_DOWN:-/usr/local/lib/watch-audio/watch-audio-down}
tries=${SLEEP_MODEM_TRIES:-20}
[ -r "$state_file" ] || exit 0

# lte-rmtfs last, and only under a stopped modem: a live one crashes without it.
systemctl stop lte-bearer.service lte-modem.service watch-audio.service 2>/dev/null

wait_off() {
    n=0
    while [ "$(cat "$state_file")" != OFFLINE ]; do
        n=$((n + 1))
        [ "$n" -le "$tries" ] || break
        sleep 1
    done
}
wait_off
# Sound brought up outside its unit (audio-up.sh by hand): release the DSP too.
if [ "$(cat "$state_file")" != OFFLINE ] && [ -x "$audio_down" ]; then
    "$audio_down" >/dev/null 2>&1
    wait_off
fi
if [ "$(cat "$state_file")" = OFFLINE ]; then
    systemctl stop lte-rmtfs.service 2>/dev/null
else
    echo "sleep-modem-off: modem still $(cat "$state_file")" >&2
fi
exit 0
