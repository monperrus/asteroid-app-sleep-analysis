"""rem_model.py: the scoring instrument on cases whose answer is known."""

from __future__ import annotations

import numpy as np

import rem_model as rm


def synthetic(seed: int, coupled: bool) -> dict:
    """A 6 h night; in REM (20 min every 90) heart rate is variable if coupled."""
    rng = np.random.default_rng(seed)
    n = 720
    rem = (np.arange(n) % 180) >= 140
    t = np.arange(0, n * 30, 5.0)
    noisy = np.repeat(rem if coupled else rng.permutation(rem), 6)
    bpm = 55 + np.where(noisy, 5 * np.sin(t / 40) + rng.normal(0, 3, len(t)), rng.normal(0, 0.5, len(t)))
    at = np.arange(0, n * 30, 0.5)
    acc = np.column_stack([at, *(rng.normal(0, 0.002, (2, len(at)))), 1 + rng.normal(0, 0.002, len(at))])
    return {"id": str(seed), "stage": np.where(rem, rm.REM, 2),
            "x": {0: rm.features(acc, t, bpm, 0.0, n, 0)}}


def score(coupled: bool) -> float:
    nights = [synthetic(s, coupled) for s in range(8)]
    return float(np.mean([rm.score_one((nights, i, ("heart",), 0))["kappa"] for i in range(4)]))


def test_known_positive_is_found():
    assert score(coupled=True) > 0.8


def test_known_negative_scores_zero():
    assert abs(score(coupled=False)) < 0.1


def test_kappa_against_sklearn():
    from sklearn.metrics import cohen_kappa_score

    rng = np.random.default_rng(0)
    a, b = rng.random(500) < 0.2, rng.random(500) < 0.4
    b[:100] = a[:100]
    assert abs(rm.kappa(a, b) - cohen_kappa_score(a, b)) < 1e-12
    assert rm.kappa(a, a) == 1.0


def test_cadence_keeps_one_15_s_median_per_period():
    t = np.arange(0, 600, 1.0)
    times, values = rm.heart_rate_at(t, t, 0, 600, 300)
    assert times.tolist() == [7.5, 307.5]
    assert values.tolist() == [7.0, 307.0]


def test_breathing_rate_and_its_variability():
    rng = np.random.default_rng(0)
    t = np.arange(0, 3600, 0.5)
    hz = np.where(t < 1800, 0.25, 0.25 + 0.08 * np.sign(np.sin(t / 45)))  # regular, then irregular
    acc = np.column_stack([t, 0.002 * np.sin(2 * np.pi * np.cumsum(hz) / 2), np.zeros_like(t), np.ones_like(t)])
    acc[:, 1:] += rng.normal(0, 0.0003, (len(t), 3))
    f = rm.breathing(acc, 0.0, 120)
    assert abs(f[10:50, 0]).max() < 1.0          # steady at the night's median
    assert f[70:110, 3].mean() > 5 * f[10:50, 3].mean()
