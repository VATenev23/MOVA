# 0005: Bus lines in the simulation (plan)

**Status:** accepted 30 Nov: build it **before the tournament**, behind a switch that is off by default, with a Thu 3 Dec 18:00 cut-off ([implementation plan](../plans/buses.md)). Originally planned for after the tournament · **Date:** 29 Nov 2026 · **Drafted by:** Valeri, idea from Valeri and Iveta

## Why

A bus can't take another route, and it carries many people. "Closing this street delays line 9 by X seconds and makes it miss a stop" means more to a city than an average car delay. SUMO simulates buses with stops, so MOVA can measure it with the same A / B / C as for cars.

## What we found (29 Nov)

**OpenStreetMap is not good enough here.**
- In our extract, the only bus route relation through the study area is **Б11** (БургасБус).
- By the team's local knowledge, Б11 doesn't run there. **Б12, 9 and others do.**
- We don't build bus routes from OSM.

**БургасБус publishes the routes and timetables** (official site):

| Line | Terminals | Through our area (official street list) | Weekday mornings (06:30–09:00) |
|---|---|---|---|
| **Б12** ([page](https://burgasbus.info/burgasbus/?page_id=6800)) | Терминал Славейков ↔ Терминал Меден рудник | to the centre: Коджакафалията → Петрова нива → Апостол Войвода; back: Апостол Войвода → Дъга → Петрова нива → Коджакафалията | from Меден рудник every 15 min (06:30, 06:45 … 09:00); from Славейков 06:42, then every 15 min |
| **9** ([page](https://burgasbus.info/burgasbus/?page_id=6799)) | Терминал Меден рудник ↔ Терминал Славейков | the same streets | from Меден рудник 06:30, 06:45, 06:55, 07:10, 07:20, 07:30, 07:45, 08:00, 08:10, 08:25, 08:30, 08:45, 09:00 |
| **91** (same page) | Славейков → Меден рудник | Апостол Войвода → Дъга → Петрова нива → Коджакафалията | some line-9 runs on school days (no separate timetable) |
| **92** (same page) | Меден рудник → Славейков → Гробищен парк | Коджакафалията → Петрова нива → Апостол Войвода | some Saturday runs (no separate timetable) |

- Other lines may also serve the district. The full list is on the site's [transport scheme](https://burgasbus.info/burgasbus/?page_id=5714) and hasn't been checked yet.
- The stop lists on the site are images.

**Open data on request:** БургасБус provides **GTFS** (routes, stops, timetables, real-time positions) on request ([Достъп до данни](https://burgasbus.info/burgasbus/?page_id=15477)), with terms and an application form. GTFS would give the exact stops, shapes and times. **Applying is for the team** (AGENTS.md: we don't contact anyone on our own).

**What it means for the current closure** (estimate from the existing results; no buses simulated yet):
- **Toward the centre:** the street list "Петрова нива → Апостол Войвода" maps in our network to **Петрова нива → Константин Петканов → Дъга → Апостол Войвода**. The closed section (way 332219043) is **not** on it. That matches the team's view that no line uses the closed road.
- **But the start of the detour is shared.** In B, Константин Петканов goes from 0 to **407 cars**: the bus turns right onto Дъга there, and the detouring cars turn left.
- **Car travel times along the bus path barely change**: 39.8 s in A, 39.2 s in B. So for *this* closure the bus effect is probably small. Real buses also stop and are slower, which only a real bus simulation can show.
- ~~C4 doesn't block the buses.~~ **Corrected 1 Dec by the bus simulation:** the buses toward the centre do use the Константин Петканов → Дъга turn on our network, so C4 sends them round.
  - Run: C4 with buses, one seed (#119, #120).
  - Toward the centre, both lines detour **240 m** compared with A: line 9 is **+60 s** slower than in B, and Б12 is **+47 s**.
  - Toward Меден рудник, the buses don't use that turn: line 9 is −25 s and Б12 is +2 s.
  - All 18 buses arrive and no stop is missed.
  - C4 still fails the quality check, because of car teleports.
  - These are one run with 4–5 buses per line, so the size of the change is noisy. The detour itself is not: it comes from the network.
- **Where it would matter:** a closure of Апостол Войвода or Дъга, or a light on that path. Buses become most valuable **together with choosing another street to close**, which is also post-tournament work.

## Contact log

| Date | Who | What | Result |
|---|---|---|---|
| 29 Nov 2026 | Valeri | Emailed danni@burgasbus.info (the address in their terms, чл. 5, ал. 2). Asked whether static GTFS (Level 1/2) is already published and where, or whether the Заявление and Декларация can be filed on paper (no qualified e-signature). Lines 9, 91, 92, Б12 or the whole network; static data only; non-commercial school project; CC BY 4.0 attribution "Източник: „Бургасбус“ ЕООД / Община Бургас" | waiting |
| 30 Nov 2026 | Valeri | Called the open-data contact (on holiday). Explained that we need the data before the tournament on Friday | He promised the data by Wed 2 or Thu 3 Dec. Format (static GTFS, real-time, or both) still to confirm |

Under their terms a formal request is answered **within 14 days** (once extendable by 14). Unless the data is already public, it arrives after the tournament, which fits this plan.

## Design

1. **Line data:** `data/regions/meden-rudnik/transit.json`.
   - Per line and direction: the stops in the study area (as OSM nodes or ways, like every other place in MOVA), the morning departures converted to model time, and **the source and date** ("burgasbus.info timetable, read 29 Nov 2026" or "GTFS, version …").
   - Typed by hand from the official page until GTFS arrives. Then a small script reads the GTFS instead.
2. **Simulation** (`packages/simulation`):
   - a bus vehicle type (12 m, slower acceleration) and bus stops (SUMO `busStop`) on the right lanes, with an assumed **dwell time** (e.g. 20 s, labelled);
   - each bus's route is computed **stop to stop** in the scenario's network, so a closure or turn ban gives a **detour** automatically. A stop that can't be reached is a **missed stop**, reported, never silently dropped;
   - the same buses at the same times in A, B and C.
3. **Accounting:** buses are trips like any other, with their own group `bus:<line>:<direction>`. Every bus ends as arrived / running / not departed / unroutable, and the counts add up.
4. **Results:** an optional `transit` per scenario in `packages/contracts`. Per line and direction:
   - buses completed;
   - mean and P90 time through the area;
   - the change against A (or B for C);
   - stops served or missed;
   - extra metres of detour.
5. **Find variants:** a rule like the access check (decision 0003): **a measure that makes a bus miss a stop is rejected** with that reason.
6. **Site (Iveta):** the lines and stops on the map, a "Градски транспорт" panel ("линия 9 към центъра: +40 сек, всички спирки обслужени"), and warnings for missed stops.
7. **Tests:**
   - a toy network with one bus line: baseline, a closure that forces a detour, a closure that cuts a stop;
   - accounting adds up;
   - the same buses in A, B and C.

## Honest limits (to state in the results)

- **Few buses:** about 4–6 per line per hour. One unlucky light changes the mean, so use more seeds and report "faster in N of M paired runs", as Find variants already does.
- **Not modelled:** passengers, boarding times, crowding and bus lanes. Dwell time is an assumption.
- **The timetable is a plan,** not observed bus positions. GTFS real-time could later be compared with the model, like a count.
- **Adding buses changes the car results slightly** (buses take road space). So every number in the docs would be rerun, which is one more reason to do this **after** the tournament.

## Effort and order

| Step | Who | Time |
|---|---|---|
| Ask БургасБус for GTFS (or type the 4 lines by hand) | team | 1 h |
| Simulation, accounting, contract, tests | Valeri | ~2 days |
| Map layer and panel | Iveta | ~1 day |
| "Choose another street to close" (makes buses matter) | both | ~2 days, separate plan |

**Before the tournament (original plan, replaced on 30 Nov):** nothing in the code. In the defence, if asked about public transport: *"We checked: OSM's bus routes are wrong for Меден рудник, and БургасБус's official timetables show lines 9, 91, 92 and Б12 on the streets next to the closure. For this closure they share only the start of the detour. Buses are our next step, with real stops and timetables, so we can measure the delay per line."*
