"""sleep-modem-off stops LTE and sound, rmtfs only under a stopped modem."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent
SCRIPT = ROOT / "sleep-modem-off.sh"


def run(tmp_path: Path, state: str | None, off_by: str) -> tuple[list[str], str]:
    """Run with a fake modem that goes OFFLINE through `off_by`; calls, stderr."""
    calls, modem, down = tmp_path / "calls", tmp_path / "state", tmp_path / "down"
    calls.write_text("")
    if state is not None:
        modem.write_text(state + "\n")
    fake = tmp_path / "systemctl"
    fake.write_text(
        f'#!/bin/sh\necho "$@" >> {calls}\n'
        f'case "$*" in *lte-modem*) [ {off_by} = units ] && echo OFFLINE > {modem};; esac\ntrue\n'
    )
    down.write_text(f"#!/bin/sh\necho audio-down >> {calls}\n[ {off_by} = down ] && echo OFFLINE > {modem}\n")
    fake.chmod(0o755)
    down.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "SLEEP_MODEM_STATE": str(modem),
        "SLEEP_AUDIO_DOWN": str(down),
        "SLEEP_MODEM_TRIES": "1",
    }
    done = subprocess.run(["sh", str(SCRIPT)], env=env, check=True, capture_output=True, text=True)
    return calls.read_text().splitlines(), done.stderr


UNITS = "stop lte-bearer.service lte-modem.service watch-audio.service"


def test_units_turn_it_off(tmp_path: Path) -> None:
    assert run(tmp_path, "ONLINE", "units") == ([UNITS, "stop lte-rmtfs.service"], "")


def test_already_off_is_silent(tmp_path: Path) -> None:
    assert run(tmp_path, "OFFLINE", "units") == ([UNITS, "stop lte-rmtfs.service"], "")


def test_sound_started_outside_its_unit(tmp_path: Path) -> None:
    assert run(tmp_path, "ONLINE", "down") == ([UNITS, "audio-down", "stop lte-rmtfs.service"], "")


def test_stuck_modem_keeps_rmtfs_and_does_not_block_the_recording(tmp_path: Path) -> None:
    calls, err = run(tmp_path, "ONLINE", "never")
    assert calls == [UNITS, "audio-down"]
    assert "modem still ONLINE" in err


def test_no_modem_does_nothing(tmp_path: Path) -> None:
    assert run(tmp_path, None, "units") == ([], "")


def test_recorder_runs_it_before_the_recording_and_installs_it() -> None:
    lines = (ROOT / "sleep-recorder.service").read_text().splitlines()
    assert lines.index("ExecStartPre=-/usr/local/bin/sleep-modem-off") < next(
        i for i, line in enumerate(lines) if line.startswith("ExecStart=")
    )
    assert '"$src/sleep-modem-off.sh" /usr/local/bin/sleep-modem-off' in (ROOT / "install-on-watch.sh").read_text()
