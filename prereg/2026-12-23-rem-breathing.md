# Pre-registration: does breathing, seen by the accelerometer, make REM reportable?

Registered 2026-12-23, before any stage label is compared with breathing.

## Why
Breathing is less regular in REM, and the accelerometer is already recorded,
so it costs no battery. Seen before registering, without stages: at one sample
per 0.5 s a breathing peak persists from one still minute to the next in most
of the 30 `sleep-accel` recordings (e.g. 60 % of minutes against 40 % shuffled),
and only faintly on this watch (27 % against 21 % on 2026-12-23).

## Data, model, statistic
As `2026-12-23-rem-vs-psg.md`: the same 30 people, model and leave-one-out.
The data were already used once, so a narrow pass would be weak evidence.
Added features, from the strongest 0.13-0.5 Hz component of the acceleration
in the 60 s around each epoch: its rate (relative to the night's median,
smoothed), the variability of the rate over 5 and 10 min, its share of the
band and its power.

## Decision rule
- GO (free): with heart rate every 300 s + breathing, mean kappa >= 0.40 and
  median REM share error <= 6 points.
- GO (costly): the same with heart rate every 60 s.
- Otherwise STOP: no REM from this watch's movement, bpm and breathing.
A GO still has to pass the check on own nights, with new recordings.

## Prediction
Breathing adds 0.02-0.08 to kappa at 300 s; no GO.

## Results, 2026-12-23 (`rem_model.py score DIR --only breathing`, run once)
**Verdict: STOP.** Mean kappa (SE), median REM share error:
- heart rate every 300 s + breathing: 0.32 (0.04), 9.7 points; +0.08 (SE 0.02)
  over the same without breathing
- heart rate every 60 s + breathing: 0.38 (0.04), 9.1 points; +0.04 (0.02)

Both miss 0.40 and 6 points. The gain at 300 s is at the top of the predicted
range: free breathing is worth about as much as heart rate every 60 s
instead of every 300 s (0.34), on the lab watch, where breathing is clearer.
