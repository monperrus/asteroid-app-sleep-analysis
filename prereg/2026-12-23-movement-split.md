# Pre-registration: body movements against arm movements in real sleep, without labels

Registered 2026-12-23, before heart rate was compared with any movement.

## Question
Do the movements of real nights fall into groups by themselves, is the large
group whole-body movement, and can the nightly wrist turns be split with it?

## Data
The 30 nights of `sleep-accel` (as in `2026-12-23-rem-vs-psg.md`), thinned to
2 samples/s, with heart rate every ~5 s; and the own night of 2026-12-22/23, the
only one without gaps (older recorders lost 22-50 % of the time). Sleep stages
are not used.

## Method
- Movement: samples whose change of acceleration exceeds 15 mg and 5 times the
  night's median, merged when less than 10 s apart. Energy: log10 of the summed
  change (mg). Tilt: gravity direction over the 30 s before against the 30 s after.
- Clustering: Gaussian mixture, 2 components, on the energy only, fitted on 29
  people and applied to the 30th. "Large" is the upper component.
- Judge, never seen by the clustering: the heart-rate rise. Baseline: median
  60 to 10 s before onset. Rise: maximum from 3 s before onset to 20 s after the
  end, in % of baseline, minus the median of the same measure at still times
  of the same night with the same window length. Only movements with no other in the 60 s before.

## Known knowledge
In sleep, whole-body movements raise heart rate by 25.6 %, movements of one
segment by 5.4 %, and for the latter the rise does not depend on their size
(doi 10.1038/s41598-025-29723-7). Trunk position shifts: 1.6/h (SD 0.7, doi
10.2147/NSS.S145777) to 3.2/h (the first paper).

## Decision rule
- A, the large group is whole-body movement: median rise at least 2 times that
  of the small group, and higher in at least 24 of 30 people.
- B, wrist turns (tilt > 45 degrees) can be split: among turns, the rise grows
  with energy, mean within-person Spearman >= 0.2 with permutation p < 0.01.
- C, it transfers to this watch: a mixture fitted on the own night alone puts its
  cut within 0.3 log10 units of the lab cut.
A + C: report large movements per hour as probable whole-body movements.
A + B + C: also split the wrist turns. Not A: nothing changes in `turns.py`.

## Seen before registering
Energies, without heart rate: two components fit far better than one (BIC 9864
against 10861), three slightly better still (9741). Large movements: 7.0/h; with
tilt > 30 degrees 2.2/h, so agreement with the published rates is not a test.
95 % of the wrist turns are in the large group, hence question B.

## Limits
A large arm movement can also disturb an optical heart-rate reading. As a check,
the rise is also given from readings after the movement's end only.

## Prediction
A holds, C holds, B fails.

## Results, 2026-12-23 (`movements.py validate`, run once)
**Verdict: A holds, B and C fail. `turns.py` does not change yet.**
- A: heart rate rises by 14.4 % with large movements and 1.8 % with small ones,
  higher in 29 of 30 people (30 of 30 with readings after the end only).
- B: among 186 wrist turns of 20 people, mean rho 0.17 (p = 0.02) < 0.2; after
  the end only, 0.11 (p = 0.11). Wrist turns cannot be split by energy.
- C: cut at 2.08 on the own night, 2.67 in the lab.

Exploratory, after the verdict: C asked too much of one night. Cuts of single lab
nights run from 1.8 to 3.1 (23 of 30 within 0.3 of the pooled cut), and the
own night's bootstrap 90 % range is 2.0-2.8; five pooled lab nights give 2.5-2.8.
On the own night, large movements that end in a new position (tilt > 30
degrees) are 3.9-4.0/h for any cut from 2.08 to 3.0.

A limit seen the same day: in the awake session (`2026-12-23-body-rolls.md`),
at 2 samples/s, all 10 arm-only moves are above the cut, like all 10 body rolls.
So "large" does not exclude a big deliberate arm move; the heart rate only
says that in sleep the large movements are, as a group, whole-body ones.

## Follow-up, registered 2026-12-23 before the nights exist
The first 5 own nights after 2026-12-23 with at least 5 h recorded off the
charger and less than 5 % of the time in gaps over 2 s, pooled, one mixture:
- cut within 0.3 of 2.67: C holds, and with A, `turns.py` reports per night
  the large movements that end in a new position (tilt > 30 degrees) as probable
  whole-body turns, and the small movements as probable arm movements;
- otherwise STOP: the lab clusters do not describe this watch.
If any of these nights has continuous heart rate, the rise of large and small
movements is reported next to the verdict, without changing it.
