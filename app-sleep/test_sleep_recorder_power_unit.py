"""Contract checks for the recorder's temporary sensor power dependency."""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).parent


def test_recorder_scopes_sensorfwd_to_its_lifetime() -> None:
    recorder = (ROOT / "sleep-recorder.service").read_text()
    assert "ExecStartPre=+/bin/systemctl start sensorfwd.service" in recorder
    assert "ExecStopPost=+/bin/systemctl stop sensorfwd.service" in recorder


def test_recorder_has_no_sensorfwd_requirement_that_can_deadlock_shutdown() -> None:
    recorder = (ROOT / "sleep-recorder.service").read_text()
    assert "Requires=sensorfwd.service" not in recorder
    assert "sleep-recorder-power.service" not in recorder


def test_recorder_turns_wifi_off_and_restores_only_what_it_turned_off() -> None:
    recorder = (ROOT / "sleep-recorder.service").read_text()
    start = next(line for line in recorder.splitlines() if "connmanctl disable wifi" in line)
    stop = next(line for line in recorder.splitlines() if "connmanctl enable wifi" in line)
    assert start.startswith("ExecStartPre=+") and stop.startswith("ExecStopPost=+")
    # The marker is written before Wi-Fi goes off, and Wi-Fi comes back only with it.
    assert start.index("touch /run/sleep-recorder-disabled-wifi") < start.index("connmanctl disable wifi")
    assert "[ -e /run/sleep-recorder-disabled-wifi ]" in stop


def test_recorder_turns_bluetooth_off_through_bluez_and_restores_it() -> None:
    recorder = (ROOT / "sleep-recorder.service").read_text()
    start = next(line for line in recorder.splitlines() if "bluetoothctl power off" in line)
    stop = next(line for line in recorder.splitlines() if "bluetoothctl power on" in line)
    assert start.startswith("ExecStartPre=+") and stop.startswith("ExecStopPost=+")
    assert start.index("touch /run/sleep-recorder-disabled-bluetooth") < start.index("bluetoothctl power off")
    assert "[ -e /run/sleep-recorder-disabled-bluetooth ]" in stop
    # rfkill or connmanctl would cut the chip under bluesleep, which then holds a wake lock.
    commands = "\n".join(line for line in recorder.splitlines() if line.startswith("Exec"))
    assert "rfkill" not in commands and "disable bluetooth" not in commands


def test_recorder_turns_always_on_display_off_and_restores_it() -> None:
    recorder = (ROOT / "sleep-recorder.service").read_text()
    start = next(line for line in recorder.splitlines() if "--set-low-power-mode=disabled" in line)
    stop = next(line for line in recorder.splitlines() if "--set-low-power-mode=enabled" in line)
    assert start.startswith("ExecStartPre=+") and stop.startswith("ExecStopPost=+")
    assert start.index("touch /run/sleep-recorder-disabled-lpm") < start.index("--set-low-power-mode=disabled")
    assert "[ -e /run/sleep-recorder-disabled-lpm ]" in stop
