#!/usr/bin/env python3
"""REM vs not-REM from wrist movement and heart rate, scored against polysomnography.

    rem_model.py score DATASET_DIR [--json]       leave-one-subject-out on PhysioNet sleep-accel
    rem_model.py nights DATASET_DIR NIGHT.jsonl... [--json]
                                                  train on the dataset, apply to own nights

DATASET_DIR holds, per subject of PhysioNet sleep-accel 1.0.0,
`<id>_labeled_sleep.txt`, `<id>_heartrate.txt` and `<id>_acc.npz` (array `a`:
seconds, x, y, z in g, one sample per 0.5 s). The question, the model and the
decision rule are fixed in prereg/2026-12-23-rem-vs-psg.md, and for breathing
in prereg/2026-12-23-rem-breathing.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np

EPOCH_S = 30
REM = 5
CADENCES = (0, 60, 120, 300)  # seconds between heart-rate readings, 0 = continuous
READING_S = 15
ANALYZER = Path(__file__).with_name("analyze_sleep.py")


def heart_rate_at(t: np.ndarray, bpm: np.ndarray, start: float, end: float, period: int) -> tuple[np.ndarray, np.ndarray]:
    """Readings as the recorder would take them: a 15 s median every `period` s (0: every 30 s, 30 s wide)."""
    step, width = (period, READING_S) if period else (EPOCH_S, EPOCH_S)
    times, values = [], []
    for begin in np.arange(start, end, step):
        lo, hi = np.searchsorted(t, [begin, begin + width])
        if hi > lo:
            times.append(begin + width / 2)
            values.append(float(np.median(bpm[lo:hi])))
    return np.array(times), np.array(values)


def smooth(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian smoothing over epochs, edges renormalized."""
    half = int(np.ceil(3 * sigma))
    kernel = np.exp(-0.5 * (np.arange(-half, half + 1) / sigma) ** 2)
    weight = np.convolve(np.ones(len(a)), kernel)[half:half + len(a)]
    return np.convolve(a, kernel)[half:half + len(a)] / weight


def local_std(a: np.ndarray, half: int) -> np.ndarray:
    return np.array([np.std(a[max(0, i - half):i + half + 1]) for i in range(len(a))])


def features(acc: np.ndarray, hr_t: np.ndarray, hr: np.ndarray, start: float, n: int, period: int) -> dict[str, np.ndarray]:
    """Per-epoch features by group; everything is relative to the night, so units and sensors cancel out."""
    centre = start + (np.arange(n) + 0.5) * EPOCH_S
    jerk = np.abs(np.diff(np.linalg.norm(acc[:, 1:], axis=1)))
    epoch = ((acc[1:, 0] - start) // EPOCH_S).astype(int)
    inside = (epoch >= 0) & (epoch < n)
    count = np.bincount(epoch[inside], minlength=n)
    total = np.bincount(epoch[inside], weights=jerk[inside], minlength=n)
    have = count > 0
    activity = np.interp(np.arange(n), np.flatnonzero(have), total[have] / count[have])
    ratio = np.log(np.maximum(activity, 1e-6) / np.median(activity))
    moved = ratio > np.log(3)
    since = np.empty(n)
    ago = 60.0
    for i in range(n):
        ago = 0.0 if moved[i] else min(ago + 0.5, 60.0)
        since[i] = ago
    movement = [ratio, smooth(ratio, 2), smooth(ratio, 10), smooth(moved.astype(float), 10), since]

    t, bpm = heart_rate_at(hr_t, hr, start, start + n * EPOCH_S, period)
    level = np.interp(centre, t, bpm)
    spread = max(float(np.subtract(*np.percentile(level, [75, 25]))), 2.0)
    norm = (level - np.median(level)) / spread
    change = smooth(norm, 4) - smooth(norm, 20)  # Walch's difference of Gaussians: 2 min - 10 min
    heart = [norm, smooth(norm, 4), smooth(norm, 20), change, local_std(norm, 5), local_std(norm, 10), local_std(change, 5)]
    hours = (np.arange(n) + 0.5) * EPOCH_S / 3600
    return {"time": hours[:, None], "movement": np.column_stack(movement), "heart": np.column_stack(heart)}


def breathing(acc: np.ndarray, start: float, n: int) -> np.ndarray:
    """Per-epoch breathing features from the strongest 0.13-0.5 Hz component in the 60 s around the epoch."""
    rate_hz = 2.0
    grid = np.arange(start - 30, start + n * EPOCH_S + 30, 1 / rate_hz)
    x = np.column_stack([np.interp(grid, acc[:, 0], acc[:, k]) for k in (1, 2, 3)])
    size, step = int(60 * rate_hz), int(EPOCH_S * rate_hz)
    ramp = np.arange(size) - (size - 1) / 2
    window = np.hanning(size)[:, None]
    freq = np.fft.rfftfreq(1024, 1 / rate_hz)
    band = (freq >= 0.13) & (freq <= 0.5)
    rate, share, power = np.empty(n), np.empty(n), np.empty(n)
    for i in range(n):
        y = x[i * step + step // 2:i * step + step // 2 + size]
        y = y - y.mean(axis=0)
        y = y - np.outer(ramp, ramp @ y / (ramp @ ramp))
        spectrum = (np.abs(np.fft.rfft(y * window, 1024, axis=0)) ** 2).sum(axis=1)
        peak = freq[np.argmax(np.where(band, spectrum, 0))]
        total = spectrum[band].sum() + 1e-12
        rate[i], power[i] = peak * 60, np.log(total)
        share[i] = spectrum[band & (np.abs(freq - peak) < 0.03)].sum() / total
    rel = rate - np.median(rate)
    return np.column_stack([smooth(rel, 4), smooth(rel, 20), local_std(rel, 5), local_std(rel, 10),
                            smooth(share, 2), smooth(share, 10), smooth(power - np.median(power), 4)])


def load_subject(directory: Path, subject: str) -> dict:
    labels = np.loadtxt(directory / f"{subject}_labeled_sleep.txt")
    heart = np.loadtxt(directory / f"{subject}_heartrate.txt", delimiter=",")
    acc = np.load(directory / f"{subject}_acc.npz")["a"]
    heart, acc = heart[np.argsort(heart[:, 0])], acc[np.argsort(acc[:, 0])]
    # Score only where both sensors recorded (some watches ran flat).
    end = min(labels[-1, 0] + EPOCH_S, heart[-1, 0], acc[-1, 0])
    n = int(end // EPOCH_S)
    stage = np.full(n, -1)
    index = (labels[:, 0] // EPOCH_S).astype(int)
    keep = (index >= 0) & (index < n)
    stage[index[keep]] = labels[keep, 1].astype(int)
    breath = breathing(acc, 0.0, n)
    return {"id": subject, "stage": stage,
            "x": {p: features(acc, heart[:, 0], heart[:, 1], 0.0, n, p) | {"breath": breath} for p in CADENCES}}


def matrix(night: dict, groups: tuple[str, ...], period: int) -> np.ndarray:
    return np.column_stack([night["x"][period][g] for g in groups])


def kappa(truth: np.ndarray, guess: np.ndarray) -> float:
    agree = np.mean(truth == guess)
    chance = np.mean(truth) * np.mean(guess) + (1 - np.mean(truth)) * (1 - np.mean(guess))
    return float((agree - chance) / (1 - chance)) if chance < 1 else float("nan")


def fit(nights: list[dict], groups: tuple[str, ...], period: int):
    from sklearn.ensemble import HistGradientBoostingClassifier

    x = np.vstack([matrix(n, groups, period)[n["stage"] >= 0] for n in nights])
    y = np.concatenate([n["stage"][n["stage"] >= 0] == REM for n in nights])
    return HistGradientBoostingClassifier(max_iter=100, learning_rate=0.05, max_leaf_nodes=8, min_samples_leaf=100,
                                          l2_regularization=1.0, early_stopping=False, random_state=0).fit(x, y)


def probability(model, night: dict, groups: tuple[str, ...], period: int) -> np.ndarray:
    p = model.predict_proba(matrix(night, groups, period))[:, 1]
    return np.convolve(p, np.ones(5), "same") / np.convolve(np.ones(len(p)), np.ones(5), "same")


def threshold(nights: list[dict], groups: tuple[str, ...], period: int) -> float:
    """The cut that maximizes the mean kappa of held-out training subjects (5 folds over subjects)."""
    held = []
    for fold in range(5):
        model = fit([n for i, n in enumerate(nights) if i % 5 != fold], groups, period)
        for n in nights[fold::5]:
            scored = n["stage"] >= 0
            held.append((n["stage"][scored] == REM, probability(model, n, groups, period)[scored]))
    held = [(y, p) for y, p in held if y.any()]
    cuts = np.arange(0.10, 0.71, 0.02)
    return float(cuts[np.argmax([np.mean([kappa(y, p >= c) for y, p in held]) for c in cuts])])


def score_one(job: tuple[list[dict], int, tuple[str, ...], int]) -> dict:
    nights, i, groups, period = job
    train, test = nights[:i] + nights[i + 1:], nights[i]
    cut = threshold(train, groups, period)
    scored = test["stage"] >= 0
    truth = test["stage"][scored] == REM
    guess = probability(fit(train, groups, period), test, groups, period)[scored] >= cut
    asleep = test["stage"][scored] > 0
    return {"id": test["id"], "kappa": kappa(truth, guess) if truth.any() else None,
            "sensitivity": float(guess[truth].mean()) if truth.any() else None,
            "specificity": float(1 - guess[~truth].mean()),
            "rem_pct": 100 * float(truth[asleep].mean()), "guess_pct": 100 * float(guess[asleep].mean())}


CONFIGS = {
    "time only": (("time",), 0),
    "movement + time": (("time", "movement"), 0),
    "all, HR continuous": (("time", "movement", "heart"), 0),
    "all, HR every 60 s": (("time", "movement", "heart"), 60),
    "all, HR every 120 s": (("time", "movement", "heart"), 120),
    "all, HR every 300 s": (("time", "movement", "heart"), 300),
    "HR 60 s + breathing": (("time", "movement", "heart", "breath"), 60),
    "HR 300 s + breathing": (("time", "movement", "heart", "breath"), 300),
}


def subjects(directory: Path) -> list[str]:
    return sorted(p.name.removesuffix("_acc.npz") for p in directory.glob("*_acc.npz"))


def score(directory: Path, only: str = "") -> dict[str, dict]:
    with ProcessPoolExecutor(8) as pool:
        names = subjects(directory)
        nights = list(pool.map(load_subject, [directory] * len(names), names))
        configs = {name: config for name, config in CONFIGS.items() if only in name}
        jobs = [(nights, i, *config) for config in configs.values() for i in range(len(nights))]
        rows = list(pool.map(score_one, jobs))
    result = {}
    for k, name in enumerate(configs):
        part = rows[k * len(nights):(k + 1) * len(nights)]
        kappas = [r["kappa"] for r in part if r["kappa"] is not None]
        error = [abs(r["guess_pct"] - r["rem_pct"]) for r in part]
        result[name] = {"mean_kappa": float(np.mean(kappas)), "sd_kappa": float(np.std(kappas, ddof=1)),
                        "se_kappa": float(np.std(kappas, ddof=1) / len(kappas) ** 0.5),
                        "sensitivity": float(np.mean([r["sensitivity"] for r in part if r["sensitivity"] is not None])),
                        "specificity": float(np.mean([r["specificity"] for r in part])),
                        "median_share_error": float(np.median(error)), "subjects": part}
    return result


def load_night(path: Path) -> dict:
    """An own recording, from the analyzer's sleep onset to its offset."""
    acc, heart = [], []
    for line in path.open():
        event = json.loads(line)
        if event["type"] not in ("movement", "heart_rate"):
            continue
        t = datetime.fromisoformat(event["observed_at"].replace("Z", "+00:00")).timestamp()
        if event["type"] == "movement":
            a = event["accelerometer"]
            acc.append((t, a["x"] / 1000, a["y"] / 1000, a["z"] / 1000))
        elif event["heart_rate"]["bpm"]:
            heart.append((t, event["heart_rate"]["bpm"]))
    with tempfile.TemporaryDirectory() as tmp:
        link, epochs = Path(tmp) / "night.jsonl", Path(tmp) / "epochs.csv"
        link.symlink_to(path.resolve())
        subprocess.run([sys.executable, str(ANALYZER), "--analyze", str(link), "--epochs", str(epochs)],
                       check=True, stdout=subprocess.DEVNULL)
        asleep = [float(r["start_unix"]) for r in csv.DictReader(epochs.open()) if r["stage"] != "wake"]
    a, h = np.array(sorted(acc)), np.array(sorted(heart))
    start = float(a[0, 0])
    n = int((a[-1, 0] - start) // EPOCH_S)
    breath = breathing(a, start, n)
    return {"id": path.stem, "start": start, "stage": np.full(n, -1),
            "onset": int((min(asleep) - start) // EPOCH_S), "offset": int((max(asleep) - start) // EPOCH_S) + 1,
            "x": {p: features(a, h[:, 0], h[:, 1], start, n, p) | {"breath": breath} for p in CADENCES}}


def describe(night: dict, guess: np.ndarray) -> dict:
    window = guess[night["onset"]:night["offset"]]
    half = len(window) // 2
    first = np.flatnonzero(window)
    return {"night": night["id"], "hours": round(len(window) / 120, 1), "rem_pct": round(100 * float(window.mean()), 1),
            "first_half_min": float(window[:half].sum() / 2), "second_half_min": float(window[half:].sum() / 2),
            "first_rem_after_min": float(first[0] / 2) if len(first) else None}


def own_nights(directory: Path, paths: list[Path]) -> dict[str, list[dict]]:
    with ProcessPoolExecutor(8) as pool:
        names = subjects(directory)
        train = list(pool.map(load_subject, [directory] * len(names), names))
        own = list(pool.map(load_night, paths))
        cuts = list(pool.map(threshold, *zip(*[(train, *c) for c in CONFIGS.values()])))
    result = {}
    for (name, config), cut in zip(CONFIGS.items(), cuts):
        model = fit(train, *config)
        result[name] = [describe(n, probability(model, n, *config) >= cut) for n in own]
    return result


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["score", "nights"])
    p.add_argument("dataset", type=Path)
    p.add_argument("recordings", nargs="*", type=Path)
    p.add_argument("--only", default="", help="score: only the feature sets whose name contains this")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    if args.command == "score":
        result = score(args.dataset, args.only)
        if args.json:
            print(json.dumps(result))
            return 0
        for name, r in result.items():
            print(f"{name:20s} kappa {r['mean_kappa']:.2f} +-{r['se_kappa']:.2f} (SE)  REM found {r['sensitivity']:.0%}  "
                  f"not-REM kept {r['specificity']:.0%}  median share error {r['median_share_error']:.1f} points")
        return 0
    nights = own_nights(args.dataset, args.recordings)
    if args.json:
        print(json.dumps(nights))
        return 0
    for name, rows in nights.items():
        print(name)
        for r in rows:
            print(f"  {r['night']}  {r['hours']} h  REM {r['rem_pct']} %  halves {r['first_half_min']:.0f}/"
                  f"{r['second_half_min']:.0f} min  first after {r['first_rem_after_min']} min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
