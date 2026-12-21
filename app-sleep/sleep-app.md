# Sleep app: first working step

This is a privacy-preserving sleep/wake research prototype, not a medical
device and not a sleep-stage classifier. Movement is the primary signal;
heart-rate data can later help identify likely quiet wakefulness but must not
be treated as clinical-grade data.

## Step 1: capture an overnight sensor log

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
rate is still `collect_sensors.py OUT DURATION 1 0`.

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

A recording lasts ten hours unless stopped. It writes:

- JSONL data to `/home/ceres/sleep-recordings/sleep-<UTC timestamp>.jsonl`
- the collector's diagnostic output to a matching `.log` file
- its active PID to `/home/ceres/.local/state/sleep-recorder/recording.pid`
- its state for the app to `/home/ceres/.local/state/sleep-recorder/status`,
  at most every 30 s: `running|stopped STARTED UPDATED [REASON]`,
  `movement N`, `heart_rate N LAST_BPM`

The `sleep-recorder.service` system service prevents launcher shutdown from
stopping the recording. Starting an already active service is a no-op. It
starts `sensorfwd` immediately before the recording and stops it afterwards;
it also turns Wi-Fi, Bluetooth and the always-on display off for the
recording and each back on after, if it was on (Bluetooth through BlueZ, so
bluesleep holds no wake lock).
With continuous heart rate the recorder cost 38-43 mA, the AP awake about 55 %
of the night; with Wi-Fi associated too it cost 73 mA (2026-12-20/21). It
removes the PID file when the recording ends. Data files are created with owner-only permissions.

## Current user flow

Open **Sleep** in the AsteroidOS launcher before going to bed and touch
START: the button turns amber (STARTING) and the watch buzzes; after about
12 s it turns red (STOP). While recording, the app shows the elapsed time,
the number of movement samples and heart-rate readings and the last bpm,
updated every 30 s. Hold STOP for one second to end the recording; the app
then shows how the last recording ended (stopped, finished, low battery).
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
