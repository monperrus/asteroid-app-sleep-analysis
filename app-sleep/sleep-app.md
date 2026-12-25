# Sleep app: first working step

This is a privacy-preserving sleep/wake research prototype, not a medical
device and not a sleep-stage classifier. Movement is the primary signal;
heart-rate data can later help identify likely quiet wakefulness but must not
be treated as clinical-grade data.

## Step 1: capture an overnight sensor log

By default the recorder reads the sensor hub without sensorfwd.
`sleep-hal` (C, root) opens the Android sensors HAL, asks the accelerometer
for one sample per second delivered at most every 20 s (the BMI160 holds
3000 in its FIFO), and wakes the watch every 20 s with a
`CLOCK_BOOTTIME_ALARM` to flush it, so the watch sleeps between drains. The
watch repo's `sensorfw-batching/` measured 99 % of seconds kept with the watch
suspended 93 % of the time at 60 s latency (2026-11-22). The hub hands
samples over in chunks of one latency's worth whatever the flush, so at 60 s
a stop lost up to the last minute; at 20 s it loses a few seconds. Heart rate has no
FIFO: `sleep-hal` switches it on every 300 s, the first 10 s after the first
bpm are dropped (the HAL's status is almost always 0, so it cannot mark the
PPG's warm-up) and the median of the next 15 s is recorded.
`collect_sensors.py` drives it (`SLEEP_SOURCE=hal`) and writes the same
events as below, the accelerometer converted to sensorfwd's milli-g. sensorfwd
is stopped for the night, since two HAL clients fight over the sensors; if
`sleep-hal` fails to start, delivers nothing in 90 s or dies, the collector
starts sensorfwd and records the rest of the night through it as described
next.

`collect_sensors.py` streams accelerometer samples from sensorfwd's data
socket (`/run/sensord.sock`, requested interval 1 s; the HAL delivers about
every 0.65–1 s) and blocks until sensorfwd sends data. It never polls, so
it never wakes the watch by itself. Heart rate is read once every 300 s: the
HRM is started, and the median of up to 15 s of readings after the PPG's
warm-up is recorded. Movement and
heart rate are separate timestamped JSON Lines events. A movement event has
this shape:

```json
{"type":"movement","observed_at":"2026-11-17T05:33:27.213Z","monotonic_ns":1667845152669,"accelerometer":{"sensor_timestamp":1667782715,"x":979.904,"y":-49.044,"z":110.532}}
```

and a heart-rate event has this shape (`bpm` is `null` while the PPG warms up
or the watch is off the wrist):

```json
{"type":"heart_rate","observed_at":"2026-11-17T05:45:00.230Z","monotonic_ns":2360801138059,"heart_rate":{"sensor_timestamp":2360799758,"bpm":103,"status":1,"samples":1}}
```

Heart rate is sparse for battery, at a cost to staging. Streamed, the HRM
reports every 1-2 s whatever interval is asked (0 and 30 000 ms measured
2026-12-21), which wakes the watch every 1-2 s all night. One reading per
300 s (`samples` = readings in the median, 0 with `bpm` `null` when none came
within 90 s) leaves `analyze_sleep.py`'s variability feature almost empty:
the 2026-12-20/21 night resampled that way kept its sleep onset, offset and
total sleep, but its REM share fell from 10 % to 0.2 %. Published wrist
staging (Walch et al., SLEEP 2019) used bpm at ~0.2 Hz. Continuous heart
rate is still `collect_sensors.py OUT DURATION 1 0`. For a number of whole
nights, write that number to `~/.local/state/sleep-recorder/continuous-hr-nights`:
each recording uses one up, then the 300 s cadence returns. Such a night drew
53.6 mA on 2026-12-23/24, off USB from 96 %: the 10 % floor ended it after 6.1 h, so it
does not last a whole night (2026-11: 38-43 mA, on a battery charged fuller).

`sensor_timestamp` is `CLOCK_BOOTTIME` in microseconds, which keeps counting
during suspend. `observed_at` is the sample's own time, derived from it, so a
batch delivered late still gets its true time. `monotonic_ns` is when the
collector received the event. The recording length, the heart-rate cycle and
the battery check all run on `CLOCK_BOOTTIME`. When the battery falls below
10 % the collector writes a `{"type":"stopped","reason":"battery_floor",...}`
event and exits. The floor ends the recording, not other drains: on
2026-12-21 the recording stopped at 04:30 (5 %, the gauge falls fast near
empty) and the watch went flat at 04:38.

Until 2026-11-17 the collector polled `xyz` with one `dbus-send` fork per
second and kept the HRM on all night. That cost 53 mA (376 mAh in 7.07 h,
flat at 05:31) against an 8.8 mA wrist baseline.
D-Bus `heartRate` reads were cached values: `sensor_timestamp` never changed
and a reading could be stale. The previous version is
`36e0c29:app-sleep/collect_sensors.py`.

Putting the watch on the charger ends the recording after a minute, with a
`{"type":"stopped","reason":"charger"}` event: off the wrist the HRM still
reports a bpm (88-133 on the charger, 2026-12-23). A recording started on the
charger goes on until the watch has been off it once.

A recording lasts ten hours unless stopped. It writes:

- JSONL data to `/home/ceres/sleep-recordings/sleep-<UTC timestamp>.jsonl`
- the collector's diagnostic output to a matching `.log` file
- its active PID to `/home/ceres/.local/state/sleep-recorder/recording.pid`
- its state for the app to `/home/ceres/.local/state/sleep-recorder/status`,
  at most every 30 s: `running|stopped STARTED UPDATED [REASON]`,
  `movement N`, `heart_rate N LAST_BPM`

The `sleep-recorder.service` system service prevents launcher shutdown from
stopping the recording. Starting an already active service is a no-op. It
stops `sensorfwd` for the recording (and starts it after only if it ran);
it first switches the modem off (LTE and sound, `sleep-modem-off`; not restored after), and
it also turns Wi-Fi, Bluetooth and the always-on display off for the
recording and each back on after, if it was on (Bluetooth through BlueZ, so
bluesleep holds no wake lock).
With continuous heart rate the recorder cost 38-43 mA in 2026-11 (AP awake about
55 %) and 53.6 mA on 2026-12-23/24 (64 %: 67 wakes a minute, and suspending and
resuming alone took 52 % of the night, so batching the accelerometer saves little); with Wi-Fi associated too it cost 73 mA (2026-12-20/21). It
removes the PID file when the recording ends. Data files are created with owner-only permissions.

## Current user flow

Open **Sleep** in the AsteroidOS launcher before going to bed and touch
START: the button turns amber (STARTING) and the watch buzzes; after about
12 s it turns red (STOP). While recording, the app shows the elapsed time,
the number of movement samples and heart-rate readings and the last bpm,
updated every 30 s. Hold STOP for one second to end the recording; the app
then shows how the last recording ended (stopped, finished, low battery, on the
charger).
The app writes `start|stop UNIXTIME` to
`~/.local/state/sleep-recorder/command`; `sleep-control.path` (system) turns
that into `systemctl start|stop sleep-recorder.service`. The display follows
its normal blanking timers and the recording goes on with the app closed.
From a shell:

```sh
echo "" | sudo -S systemctl stop sleep-recorder.service
```

## Retrieving a recording for analysis

Recordings stay on the watch (`/home/ceres/sleep-recordings/`) until pulled
off for analysis. `analyze_sleep.py` expects local `.jsonl` files in this
repository's root. `fetch-sleep-recording.sh` copies the newest recording
there:

```sh
./fetch-sleep-recording.sh [ceres@watch-ip]
```

Defaults to `ceres@192.168.0.101`; pass a host argument if the watch's IP has
changed.

## Next steps

1. Add a status/stop screen and show the active recording duration.
2. Validate movement-derived sleep/wake estimates against a sleep diary.
3. Only then consider a conservative summary (bedtime, wake time, estimated
   total sleep, and awake periods). Do not make medical or sleep-stage claims.
