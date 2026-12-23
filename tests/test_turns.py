"""turns.py: position changes on synthetic gravity vectors."""

from __future__ import annotations

import json

import numpy as np

from turns import charger_time, find_turns


def wrist(angles_by_minute):
    t = np.arange(len(angles_by_minute) * 60, dtype=float)
    a = np.radians(np.repeat(angles_by_minute, 60))
    return t, np.column_stack([np.sin(a), np.zeros_like(a), np.cos(a)]) * 1000


def test_still_wrist_has_no_turn():
    assert find_turns(*wrist([0] * 60)) == []


def test_two_turns():
    turns = find_turns(*wrist([0] * 20 + [90] * 20 + [0] * 20))
    assert [round(s / 60) for s in turns] == [20, 40]


def test_threshold():
    assert find_turns(*wrist([0] * 20 + [40] * 20)) == []
    assert len(find_turns(*wrist([0] * 20 + [50] * 20))) == 1


def test_moves_within_three_minutes_count_once():
    assert len(find_turns(*wrist([0] * 20 + [90] + [0] * 20))) == 1


def test_half_of_the_samples_lost():
    t, xyz = wrist([0] * 20 + [90] * 20 + [0] * 20)
    keep = (t // 20) % 2 == 0
    assert len(find_turns(t[keep], xyz[keep])) == 2


def test_charger_cuts_the_night(tmp_path):
    day = [{"t": 0, "usb": 1}, {"t": 5000, "usb": 0}, {"t": 9000, "usb": 1}]
    (tmp_path / "20261223.jsonl").write_text("".join(json.dumps(s) + "\n" for s in day))
    assert charger_time(tmp_path, 0, 20000) == 8940
    assert charger_time(None, 0, 20000) == 20000
