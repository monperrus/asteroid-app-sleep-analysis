#!/usr/bin/env python3
"""Position changes per hour of sleep, night by night.

    turns.py sleep-*Z.jsonl [--battery-logs DIR] [--plot turns.png] [--json]

A position change ("turn") is a change of more than 45 degrees in the wrist's
direction relative to gravity between two one-minute medians two minutes
apart; crossings within 3 minutes of each other count once. It uses the
accelerometer only, so it does not depend on the heart-rate cadence, and it
hardly moves when half of the samples are missing.

It counts wrist rotations, not whole-body turns. Nights are counted between
the sleep onset and offset of analyze_sleep.py (movement only). With
--battery-logs (the watch repo's battery-logs/), a recording is cut when the
watch goes on the charger. Nights with less than 3 h of sleep are skipped.
The error is the counting (Poisson) error: about +-0.6/h for 19 turns in 7.7 h,
so only an average over several nights shows a trend.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np

ANGLE_DEG = 45.0
WINDOW_S = 60
MERGE_S = 180.0
MIN_SLEEP_H = 3.0
ANALYZER = Path(__file__).with_name("analyze_sleep.py")


def find_turns(t: np.ndarray, xyz: np.ndarray) -> list[float]:
    """Unix times of the position changes in samples (N,), (N, 3)."""
    order = np.argsort(t)
    t, xyz = t[order], xyz[order]
    minute = ((t - t[0]) // WINDOW_S).astype(int)
    starts = np.flatnonzero(np.r_[True, np.diff(minute) > 0])
    direction: dict[int, np.ndarray] = {}
    for lo, hi in zip(starts, np.r_[starts[1:], len(t)]):
        v = np.median(xyz[lo:hi], axis=0)
        norm = np.linalg.norm(v)
        if norm > 0:
            direction[int(minute[lo])] = v / norm
    turns: list[float] = []
    last = -np.inf
    keys = sorted(direction)
    for before, now in zip(keys, keys[2:]):
        cosine = np.clip(direction[before] @ direction[now], -1, 1)
        if np.degrees(np.arccos(cosine)) > ANGLE_DEG:
            at = float(t[0] + now * WINDOW_S)
            if at - last > MERGE_S:
                turns.append(at)
            last = at
    return turns


def seconds(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def charger_time(logs: Path | None, start: float, end: float) -> float:
    """First time in [start, end] with the charger connected, else end."""
    if logs is None:
        return end
    for path in sorted(logs.glob("[0-9]*.jsonl")):
        for line in path.read_text().splitlines():
            try:
                sample = json.loads(line)
            except ValueError:
                continue
            # the first minutes may still be on the cable
            if sample.get("usb") and start + 1800 < sample["t"] < end:
                return sample["t"] - 60
    return end


def night(path: Path, logs: Path | None = None) -> dict | None:
    lines, t, xyz = [], [], []
    for line in path.open():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        lines.append((seconds(event["observed_at"]), line))
        if event["type"] == "movement":
            a = event["accelerometer"]
            t.append(lines[-1][0])
            xyz.append((a["x"], a["y"], a["z"]))
    if len(t) < 2 or max(t) - min(t) < MIN_SLEEP_H * 3600:
        return None
    end = charger_time(logs, min(t), max(t))
    with tempfile.TemporaryDirectory() as tmp:
        cut, epochs = Path(tmp) / "night.jsonl", Path(tmp) / "epochs.csv"
        cut.write_text("".join(line for at, line in lines if at <= end))
        subprocess.run([sys.executable, str(ANALYZER), "--analyze", str(cut), "--epochs", str(epochs)],
                       check=True, stdout=subprocess.DEVNULL)
        asleep = [float(row["start_unix"]) for row in csv.DictReader(epochs.open()) if row["stage"] != "wake"]
    onset, offset = min(asleep), max(asleep) + 30
    hours = (offset - onset) / 3600
    if hours < MIN_SLEEP_H:
        return None
    times, samples = np.array(t), np.array(xyz)
    inside = (times >= onset) & (times <= offset)
    turns = find_turns(times[inside], samples[inside])
    return {
        "recording": path.name,
        "onset": datetime.fromtimestamp(onset).isoformat(timespec="minutes"),
        "offset": datetime.fromtimestamp(offset).isoformat(timespec="minutes"),
        "hours": round(hours, 2),
        "turns": len(turns),
        "per_hour": round(len(turns) / hours, 2),
        "error": round(max(len(turns), 1) ** 0.5 / hours, 2),
        "longest_still_min": round(float(np.max(np.diff([onset, *turns, offset]))) / 60),
    }


def plot(nights: list[dict], out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, blue = "#0b0b0b", "#52514e", "#2a78d6"
    mean = sum(n["turns"] for n in nights) / sum(n["hours"] for n in nights)
    # evenly spaced nights: weeks without a recording would squash the rest
    x = np.arange(len(nights))
    y = [n["per_hour"] for n in nights]
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=160, facecolor="#fcfcfb")
    ax.set_facecolor("#fcfcfb")
    ax.axhline(mean, color=muted, lw=1, ls=(0, (4, 3)), zorder=1)
    ax.text(len(nights) - 0.45, mean, f"mean\n{mean:.1f}", va="center", color=muted, fontsize=9)
    ax.errorbar(x, y, yerr=[n["error"] for n in nights], fmt="o", ms=8, color=blue, ecolor="#9ec5f4", elinewidth=2)
    ax.annotate(f"{y[-1]:.1f}", (x[-1], y[-1]), xytext=(9, -13), textcoords="offset points", color=ink, fontsize=10)
    ax.set_xticks(x, [f"{datetime.fromisoformat(n['offset']):%-d %b}\n{n['hours']:.1f} h" for n in nights])
    ax.set_xlim(-0.6, len(nights) + 0.1)
    ax.set_ylim(0, max(n["per_hour"] + n["error"] for n in nights) * 1.1)
    ax.set_ylabel("position changes per hour", color=muted)
    ax.set_title("Position changes per hour of sleep", loc="left", color=ink, fontsize=13, pad=22)
    ax.text(0, 1.03, "Morning date and hours asleep; bars: counting error (1 SD). Recorded nights only, dates not to scale.",
            transform=ax.transAxes, color=muted, fontsize=8.5)
    ax.grid(axis="y", color="#e1e0d9", lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=muted, length=0, labelsize=9)
    ax.spines[:].set_visible(False)
    fig.tight_layout()
    fig.savefig(out)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("recordings", nargs="+", type=Path)
    p.add_argument("--battery-logs", type=Path, help="directory of battery-logger day files")
    p.add_argument("--plot", type=Path, help="write the chart to this PNG")
    p.add_argument("--json", action="store_true", help="one JSON object per night")
    args = p.parse_args()
    nights = [n for path in sorted(args.recordings) if (n := night(path, args.battery_logs))]
    for n in nights:
        if args.json:
            print(json.dumps(n))
        else:
            print(f"{n['onset'].replace('T', ' ')} -> {n['offset'][11:]}  {n['hours']:4.1f} h  {n['turns']:3d} turns  "
                  f"{n['per_hour']:.2f} +-{n['error']:.2f} /h  longest still {n['longest_still_min']} min")
    if args.plot and nights:
        plot(nights, args.plot)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
