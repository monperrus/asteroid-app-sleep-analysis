#!/usr/bin/env python3
"""Fetch PhysioNet sleep-accel 1.0.0 (Walch 2019, ODC-BY) into DIR for rem_model.py.

    fetch_sleep_accel.py DIR

Labels and heart rate are kept as they are; acceleration (2 GB) is thinned
while it downloads to the first sample of every 0.5 s, about 30 MB in all.
Files already there are skipped, so a failed run can be repeated.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

BASE = "https://physionet.org/files/sleep-accel/1.0.0"


def thin(target):
    rows, last = [], None
    for line in sys.stdin:
        fields = line.split()
        if len(fields) != 4:
            continue
        t = float(fields[0])
        slot = t // 0.5
        if t < -60 or slot == last:
            continue
        last = slot
        rows.append([float(v) for v in fields])
    if len(rows) < 10000:  # under 83 min: subject 7749105 has 67 (a 7 h gap at the source)
        sys.exit(f"only {len(rows)} samples")
    np.savez_compressed(target, a=np.array(rows))


if len(sys.argv) == 3 and sys.argv[1] == "--thin":
    thin(sys.argv[2])
    sys.exit(0)
if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
    sys.exit(__doc__)
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)


def read(url):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except OSError:
            time.sleep(3 * (attempt + 1))
    raise SystemExit(f"cannot fetch {url}")


def small(subject):
    for folder, name in (("labels", "labeled_sleep"), ("heart_rate", "heartrate")):
        target = OUT / f"{subject}_{name}.txt"
        if not target.exists():
            target.write_bytes(read(f"{BASE}/{folder}/{subject}_{name}.txt"))


def motion(subject):
    target = OUT / f"{subject}_acc.npz"
    if target.exists():
        return
    part = OUT / f"{subject}_part.npz"
    curl = subprocess.Popen(["curl", "-sfL", "--retry", "5", f"{BASE}/motion/{subject}_acceleration.txt"], stdout=subprocess.PIPE)
    thin = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--thin", str(part)], stdin=curl.stdout)
    if curl.wait() == 0 and thin.returncode == 0:
        part.rename(target)
        print(subject, "ok", flush=True)
    else:
        print(subject, "FAILED", flush=True)


subjects = sorted(set(re.findall(r"(\d+)_labeled_sleep", read(f"{BASE}/labels/").decode())))
print(len(subjects), "subjects", flush=True)
with ThreadPoolExecutor(4) as pool:
    list(pool.map(small, subjects))
print("labels and heart rate done", flush=True)
with ThreadPoolExecutor(4) as pool:
    list(pool.map(motion, subjects))
print("motion done", flush=True)
