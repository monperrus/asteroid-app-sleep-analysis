# Pre-registration: whole-body rolls against arm-only moves, from the wrist

Registered 2026-12-23, before the guided session is recorded.

## Question
Can the watch tell a roll of the whole body from a move of the arm alone, and
does the gyroscope add to the accelerometer?

## Data
One guided session in bed (`calibration/bodyroll-session.sh`): 10 body rolls,
then 10 arm-only moves, one per vibration, 15 s apart. Each move is the window
from 0.6 s (after the vibration) to 12 s after its cue.

## Features
- Accelerometer: change of gravity direction, duration of movement, mean and
  peak jerk, path length of the gravity direction.
- Gyroscope: total rotation, peak rate, share of the rotation about the
  forearm axis.

## Statistic and decision rule
Leave-one-move-out logistic regression (standardized, C = 1), moves correct
of 20.
- Accelerometer GO: >= 17 of 20.
- Gyroscope is worth its power only if it adds >= 3 correct moves.
- Otherwise `turns.py` keeps counting wrist turns, and says so.

Limits: the moves are made awake, on cue, and in two blocks, so order and
class are confounded. A GO allows a trial on nights, not a claim about sleep.

## Prediction
Accelerometer 14-18 of 20; the gyroscope adds fewer than 3.

## Raw pulse (same session, descriptive)
In the still minutes: share of 10 s windows whose dominant pulse frequency is
within 5 bpm of the built-in heart rate, and whether single beats can be timed.
