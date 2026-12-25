#!/bin/sh
# install-on-watch.sh — install the Sleep app from a copy of this directory,
# run as root ON THE WATCH:
#
#   adb push app-sleep /tmp/app-sleep && adb shell sh /tmp/app-sleep/install-on-watch.sh
#   (or scp -r app-sleep ceres@WATCH:/tmp/ and ssh there:
#    echo "" | sudo -S sh /tmp/app-sleep/install-on-watch.sh)
#
# A recording in progress is not touched; the next one uses the new files.
set -eu

src=$(cd "$(dirname "$0")" && pwd)
user=${SLEEP_USER:-ceres}
home=$(getent passwd "$user" | cut -d: -f6)
[ -n "$home" ] || { echo "no user $user" >&2; exit 1; }

install -d -o "$user" -g "$user" "$home/.local/bin" "$home/.local/share/qml-apps" \
    "$home/.local/state/sleep-recorder" "$home/sleep-recordings"
install -o "$user" -g "$user" -m 644 "$src/collect_sensors.py" "$home/collect_sensors.py"
install -o "$user" -g "$user" -m 700 "$src/sleep-recorder-service.sh" "$home/.local/bin/sleep-recorder-service"
install -o "$user" -g "$user" -m 755 "$src/qml-run-sleep" "$home/.local/bin/qml-run-sleep"
install -o "$user" -g "$user" -m 644 "$src/sleep.qml" "$home/.local/share/qml-apps/sleep.qml"
install -m 755 "$src/sleep-control.sh" /usr/local/bin/sleep-control
install -m 755 "$src/sleep-hal" /usr/local/bin/sleep-hal
install -m 755 "$src/sleep-modem-off.sh" /usr/local/bin/sleep-modem-off
install -m 644 "$src/sleep-recorder.service" "$src/sleep-control.path" "$src/sleep-control.service" \
    /etc/systemd/system/
install -m 644 "$src/sleep-recorder.desktop" /usr/share/applications/sleep-recorder.desktop
# The command file must exist for the path unit and be the user's to write.
[ -e "$home/.local/state/sleep-recorder/command" ] || \
    install -o "$user" -g "$user" -m 644 /dev/null "$home/.local/state/sleep-recorder/command"
# The tile used to start a recording through this launcher script.
rm -f "$home/.local/bin/sleep-recorder-launcher"

systemctl daemon-reload
systemctl enable --now sleep-control.path >/dev/null 2>&1
uid=$(id -u "$user")
su "$user" -c "XDG_RUNTIME_DIR=/run/user/$uid systemctl --user restart asteroid-launcher.service" || true
echo "installed Sleep (tile: Sleep)"
