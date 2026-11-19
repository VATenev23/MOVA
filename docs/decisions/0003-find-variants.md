# 0003: How "Find variants" chooses (brief §9)

**Date:** 7 Nov 2026, result updated 19 Nov 2026 · **Issue:** #25 · **Owner:** Valeri · **Code:** `packages/simulation/src/simulation/variants.py` (rules), `find_variants.py` (local runner)

## The rules

1. **Candidates:** every single catalog item plus the agreed pairs from `interventions.json`. Excluded pairs and anything over 12 candidates are listed with their reason; nothing is skipped silently. The closure is in every candidate.
2. **Access first (rule 4 of decision 0002):** before a candidate is simulated, every origin → destination pair that has a route in B must still have one. Otherwise the candidate is rejected (`cuts_access`), with the pairs it cuts.
3. **Traffic levels:** each candidate runs at 0.8, 1.0 and 1.2 of the assumed demand.
   - Lower levels keep a fixed subset of the trips.
   - Higher levels copy a fixed subset with new departure times.
   - A, B and every candidate at one level get the identical trip file.
4. **Valid or never recommended:** a candidate must pass the quality check (§8.2) wherever B passes.
   - Any missing run, unfinished trip, teleport or cut-off pair makes it invalid, however fast it looks.
   - A level where **B itself fails** is outside the model's working range. It is reported, and it judges no candidate.
5. **Scores against B,** paired by level and seed, all minimised:
   - the mean trip time change;
   - the largest mean time increase of any origin → destination group (who loses most);
   - the number of changes.

   B itself (0 s, 0 s, 0 changes) takes part, so a candidate that is no better than doing nothing is dominated by B.
6. **Finalists:** the non-dominated candidates, at most 3 (the best of each score). They are rerun with seeds 43 and 44. A finalist that fails a rerun where B passed is dropped with the reason.
7. **Noise is shown:** for every finalist, the report gives in how many paired runs it was actually faster than B. A gain that isn't in every pair is labelled as within seed-to-seed variation.

## Current result: Meden Rudnik with the traffic light, 19 Nov 2026 (working model, assumed traffic)

The network now has the light at бул. Коджакафалията × Петрова нива (#66), so every number changed. Run `20261119T075322298771Z` with `python -m simulation.find_variants data/regions/meden-rudnik`: 9 candidates, 39 simulations, 43 s on one Mac (SUMO 1.28.0). The same search through the API and two workers on 18 Nov gave the same table (33 runs in 23 s), and so did Iveta's run with one Windows worker (#76).

| Traffic | A mean | B mean | B check |
|---|---|---|---|
| 0.8 (721 trips) | 138.0 s | 149.2 s | passes |
| 1.0 (901 trips) | 142.9 s | 161.6 s | passes |
| 1.2 (1081 trips) | 194.6 s | 298.7 s | **fails: teleports** |

**Traffic 1.2 is outside the working range:** B teleports there with every seed (42, 43, 44). Candidates were judged at 0.8 and 1.0, two paired runs each.

| Candidate | Valid | Mean vs B | Worst group vs B | Verdict |
|---|---|---|---|---|
| C1a (light, 50 % to Петко Росен) | yes | +10.9 s | +18.9 s (`inside->Георги Попаянов N`) | dominated by B |
| C1b (light, 35 % to Петко Росен) | **no** | — | — | teleports at 0.8 and 1.0 |
| C2 (priority along the detour) | yes | +6.0 s | +22.1 s (`бул. Коджакафалията S->Георги Попаянов N`) | dominated by B; faster than B in 1 of 2 paired runs |
| C3 (30 km/h on the cut-through) | **no** | — | — | teleports at 1.0 |
| C4 (left-turn ban into Дъга) | yes | +19.5 s | +50.3 s (`бул. Коджакафалията S->Георги Попаянов N`) | dominated by B |
| C1a + C3, C1a + C4 | **no** | — | — | teleports at 1.0 |
| C1b + C3, C1b + C4 | **no** | — | — | teleports at 0.8; unfinished trips and teleports at 1.0 |

**No finalists:** no valid candidate beats B on any score, so stage 2 only reran B. Those reruns show the seed noise: at traffic 1.0, B's mean is 161.6 / 174.1 / 159.2 s with seeds 42 / 43 / 44, a spread of about 15 s. C2's +6.0 s is inside it.

**What this honestly says:** in this working model, none of the agreed measures improves the closure, and 6 of 9 candidates don't pass the quality check at the assumed traffic (teleports, and unfinished trips for C1b + C3/C4). Compared with 7 Nov, the light at the start of the detour makes B slower (+18.7 s against A instead of +13.5 s), and C2 goes from roughly neutral to slower than doing nothing.

## Earlier result: Meden Rudnik, 7 Nov 2026 (superseded: network without the light)

Kept as history. These numbers came from the network before #66 and no longer describe the model.

Run `20261107T194849097906Z`: 9 candidates, 45 simulations, 98 s on one PC.

**Traffic 1.2 is outside the working range:** A and B both teleport there (B's mean is 286–316 s). So the candidates were judged at 0.8 and 1.0.

| Candidate | Valid | Mean vs B | Worst group vs B | Verdict |
|---|---|---|---|---|
| C1a (light, 50 % to Петко Росен) | yes | +9.7 s | +18.7 s | dominated by B |
| C1b (light, 35 % to Петко Росен) | **no** | — | — | teleports at 0.8 and 1.0 |
| **C2** (priority along the detour) | yes | **−0.7 s** | +14.8 s | **finalist** |
| C3 (30 km/h on the cut-through) | yes | +17.1 s | +42.8 s | dominated by B |
| C4 (left-turn ban into Дъга) | yes | +17.2 s | +41.9 s | dominated by B |
| C1a + C3 | yes | +33.5 s | +83.8 s | dominated by B |
| C1a + C4 | **no** | — | — | teleports at 1.0 |
| C1b + C3, C1b + C4 | **no** | — | — | unfinished trips and teleports |

**After the reruns:** C2 is confirmed valid, with a mean of −1.6 s and a worst group of +14.8 s (`inside->Тракиец W`). But it is faster than B in only **4 of 6** paired runs. B alone varies by about ±4 s between seeds at 1.0, so the gain is within the noise.

**What this honestly says:** in this working model, none of the agreed measures clearly improves the closure.

- The light (C1a/C1b), the speed limit (C3) and the turn ban (C4) make trips slower than doing nothing.
- C3 and C4 do it by pushing traffic onto longer routes.
- C2 is roughly neutral.

That is a valid result. It is also the kind of thing the tool exists to show before anyone changes the street.

## Limits

- Routes are fixed before each run (`duarouter`, free-flow times). C1 and C2 change delays only, so the model can't show drivers avoiding them.
- The traffic is assumed. Counts at Петрова нива / Георги Попаянов would change the numbers.
- The timings of the light at бул. Коджакафалията × Петрова нива (#66) and of every other light are netconvert's guesses, not measured. They still have to be checked on site with a stopwatch (PLAN.md, Traffic data).
