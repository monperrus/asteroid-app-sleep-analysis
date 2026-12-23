#!/usr/bin/env python3
"""Movements of a night, clustered without labels, and judged by the heart rate.

    movements.py validate data/sleep-accel --own sleep-20261223T000747Z.jsonl --until ISO

Method and decision rule: prereg/2026-12-23-movement-split.md.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr
from sklearn.mixture import GaussianMixture

START, END, ENERGY, TILT = range(4)


def find_movements(t: np.ndarray, mg: np.ndarray) -> np.ndarray:
    """Rows (start s, end s, log10 energy, tilt in degrees) from samples (N,), (N, 3) at about 2 Hz."""
    change = np.linalg.norm(np.diff(mg, axis=0), axis=1)
    at = t[1:]
    on = np.flatnonzero(change > max(5 * np.median(change), 15))
    if not len(on):
        return np.zeros((0, 4))
    cut = np.flatnonzero(np.diff(at[on]) > 10)
    rows = []
    for s, e in zip(np.r_[on[0], on[cut + 1]], np.r_[on[cut], on[-1]]):
        before = mg[(t > at[s] - 31) & (t < at[s] - 1)]
        after = mg[(t > at[e] + 1) & (t < at[e] + 31)]
        if len(before) < 10 or len(after) < 10:
            continue
        p, q = np.median(before, axis=0), np.median(after, axis=0)
        cosine = p @ q / np.linalg.norm(p) / np.linalg.norm(q)
        rows.append((at[s], at[e], np.log10(change[s:e + 1].sum()), np.degrees(np.arccos(np.clip(cosine, -1, 1)))))
    return np.array(rows).reshape(-1, 4)


def energy_cut(energy: np.ndarray) -> float:
    """Energy above which the upper of two Gaussian components is the more likely one."""
    g = GaussianMixture(2, random_state=0, n_init=5).fit(energy[:, None])
    low, high = np.sort(g.means_[:, 0])
    x = np.linspace(low, high, 2001)
    upper = g.predict_proba(x[:, None])[:, int(np.argmax(g.means_[:, 0]))] > 0.5
    return float(x[np.argmax(upper)])


def rise(heart: np.ndarray, start: float, end: float, after_only: bool = False) -> float:
    """Heart-rate rise in %, nan without enough readings."""
    t, bpm = heart[:, 0], heart[:, 1]
    base = bpm[(t > start - 60) & (t < start - 10)]
    peak = bpm[(t > (end if after_only else start - 3)) & (t < end + 20)]
    if len(base) < 4 or len(peak) < 2:
        return float("nan")
    return float(100 * (peak.max() / np.median(base) - 1))


def judged(moves: np.ndarray, heart: np.ndarray, rng: np.random.Generator, after_only: bool = False) -> np.ndarray:
    """Rise of each movement minus the rise at still times over the same window length; nan if not isolated."""
    out = np.full(len(moves), np.nan)
    still = [(a + 60, b) for a, b in zip(moves[:-1, END], moves[1:, START]) if b - a > 120]
    for i, m in enumerate(moves):
        if i and m[START] - moves[i - 1, END] < 60:
            continue
        length = m[END] - m[START]
        room = [(a, b - length - 20) for a, b in still if b - length - 20 > a]
        if not room:
            continue
        picks = [room[k] for k in rng.integers(len(room), size=60)]
        control = [rise(heart, s, s + length, after_only) for s in (rng.uniform(a, b) for a, b in picks)]
        if np.isfinite(control).any():
            out[i] = rise(heart, m[START], m[END], after_only) - np.nanmedian(control)
    return out


def load_lab(directory: Path) -> list[tuple[str, np.ndarray, np.ndarray, float]]:
    out = []
    for path in sorted(directory.glob("*_acc.npz")):
        name = path.name.removesuffix("_acc.npz")
        a = np.load(path)["a"]
        last = np.loadtxt(directory / f"{name}_labeled_sleep.txt")[-1, 0]
        a = a[(a[:, 0] > 0) & (a[:, 0] < last)]
        heart = np.loadtxt(directory / f"{name}_heartrate.txt", delimiter=",")
        out.append((name, find_movements(a[:, 0], a[:, 1:] * 1000), heart[np.argsort(heart[:, 0])], (a[-1, 0] - a[0, 0]) / 3600))
    return out


def load_own(path: Path, until: float) -> tuple[np.ndarray, float]:
    t, mg = [], []
    for line in path.open():
        event = json.loads(line)
        if event["type"] == "movement" and datetime.fromisoformat(event["observed_at"].replace("Z", "+00:00")).timestamp() < until:
            a = event["accelerometer"]
            t.append(a["sensor_timestamp"] / 1e6)
            mg.append((a["x"], a["y"], a["z"]))
    order = np.argsort(t)
    times = np.array(t)[order]
    return find_movements(times, np.array(mg, float)[order]), float(times[-1] - times[0]) / 3600


def validate(directory: Path, own: Path, until: float) -> dict:
    lab = load_lab(directory)
    result: dict = {"people": len(lab)}
    cuts = [energy_cut(np.concatenate([m[:, ENERGY] for k, (_, m, _, _) in enumerate(lab) if k != i])) for i in range(len(lab))]
    for label, after_only in (("rise", False), ("rise after the end", True)):
        rng = np.random.default_rng(0)
        small, large, rho, turns = [], [], [], []
        for (_, m, heart, _), cut in zip(lab, cuts):
            r = judged(m, heart, rng, after_only)
            ok = np.isfinite(r)
            big = m[:, ENERGY] > cut
            small.append(np.median(r[ok & ~big]))
            large.append(np.median(r[ok & big]))
            turn = ok & (m[:, TILT] > 45)
            if turn.sum() >= 5:
                turns.append((m[turn, ENERGY], r[turn]))
                rho.append(spearmanr(*turns[-1])[0])
        null = [np.mean([spearmanr(e, rng.permutation(v))[0] for e, v in turns]) for _ in range(2000)]
        result[label] = {"small %": round(float(np.median(small)), 1), "large %": round(float(np.median(large)), 1),
                         "people with large > small": int(np.sum(np.array(large) > np.array(small))),
                         "turns: people": len(turns), "turns: n": sum(len(e) for e, _ in turns),
                         "turns: mean rho": round(float(np.mean(rho)), 2),
                         "turns: p": round(float((1 + np.sum(np.array(null) >= np.mean(rho))) / 2001), 4)}
    cut = energy_cut(np.concatenate([m[:, ENERGY] for _, m, _, _ in lab]))
    m, hours = load_own(own, until)
    result["cut"] = {"lab": round(cut, 2), "own": round(energy_cut(m[:, ENERGY]), 2), "own movements": len(m)}
    big = m[:, ENERGY] > cut
    result["own night"] = {"hours": round(hours, 1), "large/h": round(big.sum() / hours, 1), "small/h": round((~big).sum() / hours, 1),
                           "large with tilt>30 /h": round((big & (m[:, TILT] > 30)).sum() / hours, 1)}
    result["lab large/h"] = round(float(np.mean([(m[:, ENERGY] > cut).sum() / h for _, m, _, h in lab])), 1)
    return result


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["validate"])
    p.add_argument("dataset", type=Path)
    p.add_argument("--own", type=Path, required=True)
    p.add_argument("--until", required=True, help="ISO time with offset at which the own night ends")
    args = p.parse_args()
    print(json.dumps(validate(args.dataset, args.own, datetime.fromisoformat(args.until).timestamp()), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
