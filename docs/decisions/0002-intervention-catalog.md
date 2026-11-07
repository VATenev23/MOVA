# 0002: Intervention catalog for Петрова нива (D2)

**Status:** proposal, needs agreement from both of us · **Issue:** #3 · **Due:** Thu Nov 5
**Date:** 3 Nov 2026 · **Drafted by:** Valeri

This is the list of changes "Find variants" (brief §9) may add to scenario B. **The closure of Петрова нива always stays.**

Every item names exact streets and junctions. Junctions are OSM node ids, because SUMO edge ids change when the import changes; the run turns them into SUMO edges and records the table (brief §7). Coordinates are WGS84.

## Where the problem is

Run `20261103T194610515971Z` (working model, assumed demand of 0.1 cars per home per hour, see #48 and #49). With Петрова нива closed, its 288 trips (бул. Коджакафалията S → Георги Попаянов N) take one detour:

**Константин Петканов → Дъга → unnamed street (OSM way 26312858) → unnamed street (way 26312854) → Петко Росен → Георги Попаянов**

- Every street on it is residential, two-way, with 1 lane each way.
- In B, the most waiting happens where the detour has to give way:
  - Петко Росен / unnamed street, cluster of nodes 288273373 + 288278244 (42.46165, 27.42196): 6,507 s waiting in total;
  - Петко Росен / Георги Попаянов, node 288273131 (42.46146, 27.42261): 2,408 s.

So the catalog targets three things: the merges on the detour, how much traffic goes through the residential streets, and which route it takes.

## The catalog

**Core: these four are in the minimum version.**

| # | Intervention (UI label) | Where exactly | What changes in SUMO | Changes routes? |
|---|---|---|---|---|
| C1 | **Временен светофар** at the end of the detour | Петко Росен / Георги Попаянов, node **288273131** (42.46146, 27.42261) | The node becomes a traffic light: a plain XML node patch, `type="traffic_light"`. Two fixed programs with a 90 s cycle: **C1a** 50 % of the green for Петко Росен; **C1b** 35 %. | No: only delays |
| C2 | **Предимство за обходния маршрут** | Along the detour, at nodes **288279069** (Константин Петканов / Дъга), **288277262** (Дъга / way 26312858), **288277669** (26312858 / 26312854) and **288273373 + 288278244** (26312854 / Петко Росен) | Higher `priority` on the detour edges in the driving direction (edge patch), so netconvert gives them right of way. In real life: temporary "main road" signs | No: only delays |
| C3 | **30 км/ч в жилищните улици** | Ways **26312858** and **26312854** (both directions) and the first block of Дъга, way **179865747** from 288279069 to 288277262 | `speed="8.33"` on those edges (edge patch) | **Yes.** The router then sends the detour along Дъга → Апостол Войвода → Петко Росен |
| C4 | **Забрана за ляв завой** from Константин Петканов into Дъга | Node **288279069** (42.45881, 27.41869), from Константин Петканов (way 332219042) to Дъга (way 179865747) | Delete that one connection (plain XML `<delete>` in a connection file) | **Yes.** Free-flow time of the detour goes from 83 s to 111 s. It then uses Дъга (way 26312799) → Апостол Войвода → Петко Росен |

**Extra: only if the core works by Gate 3.**

| # | Intervention | Where exactly | What changes | Changes routes? |
|---|---|---|---|---|
| E5 | **Еднопосочно движение по обхода** | Ways **26312858** and **26312854**, one-way in the detour direction (Дъга → Петко Росен) | Remove the opposite-direction edges (`--remove-edges.explicit`). Allowed only if the reachability check below passes. 18 trips start on these streets today | Yes |
| E6 | **Пренастройка на съществуващия светофар** ±10 s | бул. Коджакафалията / Апостол Войвода / Тракиец, the only light in the model (nodes 3550612064 + 3836226267 + 10017832214, around 42.4594, 27.4154) | `tlLogic` in an additional file, no network rebuild. Move 10 s from the boulevard phases to Апостол Войвода, or the other way | No |

About E6: the program SUMO generated for it is a guess (a 90 s cycle with 24 s greens), not the real timing. The Петрова нива detour doesn't pass through this light today, and only C3/C4 send traffic toward it. Expect a small effect; that is a valid result too.

## Dropped from the PLAN.md draft

- **Reverse an existing one-way street:** no one-way street on the detour qualifies (Петрова нива itself is the closed one), and it's item 2 on the cut list.
- **Local access only:** SUMO has no "destination traffic only" rule we could model honestly. Pretending to model it would break the data honesty rules.
- **Turn ban + retiming as one item:** the generator makes pairs anyway (C1 + C4).

## Rules for the generator

1. The closure of Петрова нива is in every candidate.
2. Candidates are the singles plus agreed pairs. That is at most **12 candidates** (brief §9), so with B, 39 simulations at 3 traffic levels:
   - singles: C1a, C1b, C2, C3, C4 (5), plus E5 and E6 once they are built (7);
   - pairs: C1a+C3, C1a+C4, C1b+C3, C1b+C4, C2+C4 (5).
3. Excluded combinations, and the reason is shown to the user:
   - **C2 + C3:** one gives the residential streets priority, the other tries to keep traffic out of them;
   - **C1a + C1b:** the same junction;
   - **C2 + E5:** E5 removes edges that C2 changes.
4. **Every residential zone stays reachable.** Before a candidate runs, check that every edge where a trip starts can still reach a boundary exit, and that every entry can reach every exit it reached in A. A candidate that cuts someone off is rejected with that reason, not simulated.
5. The comparison is **C vs B** (brief §4). A stays a reference, never a winner.

## Honest limits

- Our routing is fixed before the run (`duarouter`, free-flow times). C1, C2 and E6 change delays but not the routes drivers pick. In reality some drivers would avoid a new traffic light, so results for those items understate rerouting. The report must say so.
- The traffic-light programs are fixed-time guesses, not measured.
- Every result stays at data level `working_model` until there are counts.

## What we need to agree

- [ ] The 4 core items and their exact places.
- [ ] Whether E5 and E6 stay as extras or are dropped now.
- [ ] The 5 pairs and the 3 exclusions.
- [ ] The UI labels (Bulgarian, in the tables above).
