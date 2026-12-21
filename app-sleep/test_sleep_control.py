"""sleep-control turns a fresh command file into one systemctl call."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

SCRIPT = Path(__file__).parent / "sleep-control.sh"


def run(tmp_path: Path, content: str | None) -> str:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "calls"
    fake = bin_dir / "systemctl"
    fake.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
    fake.chmod(0o755)
    command = tmp_path / "command"
    if content is not None:
        command.write_text(content)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "SLEEP_COMMAND_FILE": str(command)}
    subprocess.run(["sh", str(SCRIPT)], env=env, check=True)
    return log.read_text() if log.exists() else ""


def test_fresh_start_and_stop(tmp_path: Path) -> None:
    now = int(time.time())
    assert run(tmp_path, f"start {now}\n") == "--no-block start sleep-recorder.service\n"
    assert run(tmp_path, f"stop {now}\n").endswith("--no-block stop sleep-recorder.service\n")


def test_stale_unknown_or_missing_command_does_nothing(tmp_path: Path) -> None:
    assert run(tmp_path, f"start {int(time.time()) - 600}\n") == ""
    assert run(tmp_path, f"reboot {int(time.time())}\n") == ""
    assert run(tmp_path, "start\n") == ""
    assert run(tmp_path, None) == ""
