# Body-roll calibration

A guided recording in bed, to tell body rolls from arm moves
(`prereg/2026-12-23-body-rolls.md`) and to judge the raw pulse signal. Once
installed, the "Body roll" tile starts it; vibrations lead it (cues in `bodyroll-session.sh`).
It was run once, on 2026-12-23, and is not installed any more. Results land in `/home/ceres/bodyroll/` on the watch.

`hal-probe` is built in the watch repository (`sensorfw-batching/hal-probe.c`).
Install as root: `bodyroll-session.sh` as `/usr/local/bin/bodyroll-session`,
`hal-probe` in `/usr/local/bin`, the service and path units in
`/etc/systemd/system` (`systemctl enable --now bodyroll.path`), `bodyroll-start`
in `/home/ceres/.local/bin`, `bodyroll.desktop` in `/usr/share/applications`.
