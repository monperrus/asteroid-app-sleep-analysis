"""Known positive and negative for the movement clustering and its heart-rate judge."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
import movements as mv


def night(gain: float, rng: np.random.Generator):
    """8 h, 40 small and 40 large movements 6 min apart; heart rate rises by 5 % and by 5 + gain %."""
    t = np.arange(0, 80 * 360.0 + 600, 0.5)
    mg = np.tile([0.0, 0.0, 1000.0], (len(t), 1)) + rng.normal(0, 1.5, (len(t), 3))
    heart = np.column_stack([np.arange(0, t[-1], 5.0), np.full(int(np.ceil(t[-1] / 5)), 60.0)])
    heart[:, 1] += rng.normal(0, 1, len(heart))
    big = np.arange(80) % 2 == 1
    for k in range(80):
        at = 300 + 360 * k
        n, size = (12, 400) if big[k] else (3, 30)
        i = np.searchsorted(t, at)
        mg[i:i + n] += rng.normal(0, size, (n, 3))
        during = (heart[:, 0] > at) & (heart[:, 0] < at + 15)
        heart[during, 1] *= 1.05 + (gain / 100 if big[k] else 0)
    return t, mg, heart


def test_clusters_and_judge():
    rng = np.random.default_rng(0)
    for gain in (20.0, 0.0):
        t, mg, heart = night(gain, rng)
        m = mv.find_movements(t, mg)
        big = m[:, mv.ENERGY] > mv.energy_cut(m[:, mv.ENERGY])
        assert abs(len(m) - 80) <= 2 and abs(big.sum() - 40) <= 2
        r = mv.judged(m, heart, rng)
        assert abs(np.nanmedian(r[big]) - np.nanmedian(r[~big]) - gain) < 3


def test_tilt():
    t = np.arange(0, 300, 0.5)
    mg = np.where(t[:, None] < 150, [0.0, 0.0, 1000.0], [1000.0, 0.0, 0.0]) + np.random.default_rng(0).normal(0, 1, (600, 3))
    m = mv.find_movements(t, mg)
    assert len(m) == 1 and abs(m[0, mv.TILT] - 90) < 2
