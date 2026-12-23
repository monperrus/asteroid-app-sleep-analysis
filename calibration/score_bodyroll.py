#!/usr/bin/env python3
"""Score a guided body-roll session: body rolls vs arm moves, and the raw pulse at rest.

    score_bodyroll.py SESSION.txt        (SESSION.events next to it)

The features, the statistic and the rule are those of prereg/2026-12-23-body-rolls.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy import signal
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ACC, GYR, HR, PPG = "0", "5", "21", "25"
FEATURES = ["tilt change deg", "moving s", "mean jerk", "peak jerk", "tilt path deg",
            "rotation deg", "peak rate deg/s", "forearm share"]


def load(path: Path) -> tuple[dict[str, np.ndarray], list[tuple[float, str]]]:
    rows: dict[str, list[list[float]]] = {}
    for line in path.open():
        f = line.split()
        if f and f[0] in (ACC, GYR, HR, PPG):
            rows.setdefault(f[0], []).append([float(v) for v in (f[1:] + ["0"] * 4)[:5]])
    data = {k: np.array(v) for k, v in rows.items()}
    for v in data.values():
        v[:, 0] /= 1e9
    events = [(float(a), b) for a, b in (line.split() for line in path.with_suffix(".events").open())]
    return data, events


def angle(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.degrees(np.arccos(np.clip(a @ b / np.linalg.norm(a) / np.linalg.norm(b), -1, 1))))


def move(data: dict[str, np.ndarray], cue: float) -> list[float]:
    a, g = (d[(d[:, 0] > cue + 0.6) & (d[:, 0] < cue + 12)] for d in (data[ACC], data[GYR]))
    before = data[ACC][(data[ACC][:, 0] > cue - 2) & (data[ACC][:, 0] < cue - 0.1)]
    jerk = np.abs(np.diff(np.linalg.norm(a[:, 1:4], axis=1)))
    slow = signal.sosfiltfilt(signal.butter(2, 1.0, fs=25, output="sos"), a[:, 1:4], axis=0)[::5]
    path = sum(angle(p, q) for p, q in zip(slow, slow[1:]))
    rate = np.degrees(np.linalg.norm(g[:, 1:4], axis=1))
    dt = np.clip(np.diff(g[:, 0], prepend=g[0, 0]), 0, 0.1)
    turned = np.degrees(np.abs(g[:, 1:4]) * dt[:, None]).sum(axis=0)
    return [angle(np.median(before[:, 1:4], axis=0), np.median(a[-50:, 1:4], axis=0)),
            float((np.convolve(jerk, np.ones(12) / 12, "same") > 0.15).mean() * 11.4),
            float(jerk.mean()), float(jerk.max()), path, float((rate * dt).sum()), float(rate.max()),
            float(turned[0] / turned.sum())]


def leave_one_out(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    # The default regularization is C = 1, as registered.
    right = np.zeros(len(y), bool)
    for i in range(len(y)):
        keep = np.arange(len(y)) != i
        model = make_pipeline(StandardScaler(), LogisticRegression()).fit(x[keep], y[keep])
        right[i] = model.predict(x[i:i + 1])[0] == y[i]
    return right


def pulse(data: dict[str, np.ndarray], begin: float, end: float, column: int) -> list[tuple[float, float, float]]:
    """Per 10 s window: dominant pulse (bpm), its share of the 0.6-3.5 Hz power, the built-in bpm."""
    p, h = data[PPG], data[HR]
    grid = np.arange(begin, end, 0.02)
    x = signal.sosfiltfilt(signal.butter(3, [0.6, 4], "band", fs=50, output="sos"), np.interp(grid, p[:, 0], p[:, column]))
    out = []
    for i in range(0, len(grid) - 499, 500):
        f, power = signal.periodogram(x[i:i + 500], 50, window="hann", nfft=4096)
        band = (f > 0.6) & (f < 3.5)
        best = f[band][np.argmax(power[band])]
        near = band & (np.abs(f - best) < 0.2)
        ref = h[(h[:, 0] >= grid[i]) & (h[:, 0] < grid[i] + 10) & (h[:, 1] > 0), 1]
        out.append((best * 60, power[near].sum() / power[band].sum(), float(np.median(ref)) if len(ref) else np.nan))
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    data, events = load(Path(sys.argv[1]))
    moves = [(name, move(data, t)) for t, name in events if name in ("body", "arm")]
    x, y = np.array([m for _, m in moves]), np.array([name == "body" for name, _ in moves])
    print("move " + "  ".join(FEATURES))
    for name, m in moves:
        print(f"{name:4s} " + "  ".join(f"{v:{len(f)}.2f}" for v, f in zip(m, FEATURES)))
    acc, both = leave_one_out(x[:, :5], y), leave_one_out(x, y)
    print(f"accelerometer {acc.sum()}/{len(y)} (body {acc[y].sum()}, arm {acc[~y].sum()})  "
          f"with gyroscope {both.sum()}/{len(y)}  gyroscope only {leave_one_out(x[:, 5:], y).sum()}/{len(y)}")
    print("single features: " + "  ".join(f"{f} {leave_one_out(x[:, [i]], y).sum()}" for i, f in enumerate(FEATURES)))
    still = [t for t, name in events if name == "still"]
    after = dict((name, t) for t, name in events)
    for label, begin, end in (("still 1", still[0] + 3, after["body-begin"] - 3), ("still 2", still[1] + 3, after["end"])):
        for column in (1, 2, 4):
            rows = pulse(data, begin, end, column)
            near = [abs(a - r) <= 5 for a, _, r in rows]
            print(f"{label} pulse d{column - 1}: within 5 bpm {sum(near)}/{len(rows)}  power share {np.median([s for _, s, _ in rows]):.2f}  "
                  + " ".join(f"{a:.0f}/{r:.0f}" for a, _, r in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
