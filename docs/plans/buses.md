# Buses before the tournament: implementation plan

**For:** Valeri and Iveta, each with Claude Code · **Written:** 30 Nov 2026 · **Design:** [decision 0005](../decisions/0005-public-transport.md) · **Hard cut-off:** Thu 3 Dec, 18:00

On 30 Nov БургасБус's open-data contact promised the GTFS data by Wednesday or Thursday. The team decided to build the whole of decision 0005 before the tournament, not after. This plan makes that safe: two people work in parallel, and the demo can't break.

## 0. Three rules that keep Friday safe

1. **Buses are a switch, off by default.** With it off, every run is exactly what it is today: same inputs, same hashes, same numbers. The documentation, the leaflet and `docs/validation/measurements.md` stay valid, and nothing needs rerunning.
2. **Don't wait for GTFS.** Build and test everything on the official timetables from burgasbus.info (lines 9 and Б12, already in decision 0005). When the GTFS file arrives, a script turns it into the same `transit.json`. That is the only step that waits for the data.
3. **The cut-off is Thu 18:00.** Anything not working end to end on the live server by then stays switched off. We present what works and say the rest is in progress.

## 1. Who does what, in one picture

| | Valeri (simulation and data) | Iveta (product and UI) |
|---|---|---|
| **Mon 30, evening** | **Contract PR** (§3), together | Review the contract PR |
| **Tue 1** | `transit.json` from the timetables; `simulation/transit.py` (stops, bus trips, missed stops, accounting) and tests | Map layer and „Градски транспорт“ panel against the example file; „С автобуси“ switch in „Пусни“ |
| **Wed 2** | Worker and API wiring (input role, switch, comparison); the Find variants rule; GTFS script (fixture first, real file when it comes) | Warnings for missed stops; legend; share view; e2e test with buses |
| **Thu 3, until 18:00** | Real GTFS → `transit.json`, check it against the official pages; deploy | Full click-through on the live server; screenshots for the documentation |
| **Thu 3, evening** | Rehearsal, both. Decide: buses on in the demo, or mentioned as next step | |

Each side works **only in its own folders** (AGENTS.md). The two shared pieces are the contract (§3, agreed first) and the API wiring (§4.4, Valeri writes it, Iveta reviews).

## 2. Timeline and checkpoints

| When | Checkpoint (both confirm in chat) |
|---|---|
| Mon 30, 22:00 | Contract PR merged: `transit` in the schema plus an example file. From here on, both sides build against it. |
| Tue 1, 20:00 | Valeri: `pytest` passes for the toy bus network and for Меден рудник with 9 and Б12. Iveta: the panel and the layer render from the example file. |
| Wed 2, 20:00 | **First end to end run, locally:** „Пусни“ with buses → worker → comparison with `transit` → the map shows the lines. |
| Thu 3, 12:00 | Real GTFS loaded (if it has arrived), deployed to mova-app.tech. |
| Thu 3, 18:00 | **Cut-off.** Works on the live site from a phone over mobile data → buses on in the demo. Doesn't → the switch stays hidden. |

If GTFS hasn't arrived by Thu 12:00, we deploy with the timetable data, labelled as such. That is still real, official data.

## 3. The contract: agreed first (Mon evening, both)

**Files:** `packages/contracts/comparison.schema.json`, a new `packages/contracts/examples/comparison.transit.example.json`, and `packages/contracts/README.md`. Valeri writes it and Iveta reviews it. Once merged, neither side changes it without telling the other.

**`transit` is optional in each scenario.** A run without buses has no `transit` key at all; it is never `null` and never empty. So old results and the switch-off path validate unchanged.

```jsonc
// scenarios[i].transit
{
  "source": {
    "kind": "timetable",                 // "timetable" (typed from burgasbus.info) | "gtfs"
    "label": "burgasbus.info, разписание към 29.11.2026",
    "attribution": "Източник: „Бургасбус“ ЕООД / Община Бургас",
    "clock_at_model_zero": "07:30",      // assumption, shown in the UI
    "dwell_s": 20                         // assumed stop time, shown in the UI
  },
  "lines": [
    {
      "id": "9:centre",                   // line + direction, stable across A/B/C
      "line": "9",
      "direction": "към центъра",
      "buses": { "expected": 4, "arrived": 4, "running": 0, "not_departed": 0, "unroutable": 0, "missing": 0 },
      "mean_time_s": 212.4,               // through the study area; null if none arrived
      "p90_time_s": 240.1,
      "stops": [
        { "id": "s1", "name": "Меден рудник (терминал)", "served": true },
        { "id": "s2", "name": "ул. Коджакафалията", "served": true }
      ],
      "missed_stops": 0,
      "detour_m": 0.0,                    // route length minus line length in A; 0 in A
      "geometry": { "type": "LineString", "coordinates": [[27.42, 42.46], [27.421, 42.461]] }
    }
  ],
  "stops_geojson": { "type": "FeatureCollection", "features": [] }  // Point per stop: id, name, lines[] = line ids such as "9:centre"
}
```

```jsonc
// comparisons[i].transit (only if both scenarios have buses)
{
  "9:centre": {
    "mean_time_change_s": 38.2,           // null if either side has no arrival (null ≠ 0)
    "p90_time_change_s": 41.0,
    "missed_stops_change": 0,
    "detour_change_m": 0.0,
    "same_buses_completed": true
  }
}
```

The merged contract (#113, `packages/contracts/README.md` → Buses) is the reference; this section is kept in line with it.

**Rules the schema can't express** (in `rule_problems`, both in `simulation/contract.py` and `apps/api/comparison.py`):
- `buses.expected = arrived + running + not_departed + unroutable + missing` for every line;
- A, B and C carry the same lines with the same `expected`;
- `transit` is in all scenarios of a comparison, or in none.

## 4. Valeri: simulation and data

### 4.1 `transit.json`: the line data (Tue morning)

**File:** `data/regions/meden-rudnik/transit.json` (new, in Git: small and hand-made).

```jsonc
{
  "source": { "kind": "timetable", "label": "...", "attribution": "...", "read_on": "2026-11-29",
              "urls": ["https://burgasbus.info/burgasbus/?page_id=6799", "https://burgasbus.info/burgasbus/?page_id=6800"] },
  "clock_at_model_zero": "07:30",
  "dwell_s": 20,
  "lines": [
    { "id": "9:centre", "line": "9", "direction": "към центъра",
      "stops": [ { "id": "s1", "name": "...", "lat": 42.46, "lon": 27.42 } ],
      "enter_offset_s": 0,                  // terminal departure → entering the study area (assumed)
      "departures": ["07:30", "07:45"] }    // clock times from the official page
  ]
}
```

- Lines **9** and **Б12**, both directions. 91 and 92 have no timetable of their own, so they are left out, and the README says so.
- **Stops:** the official stop lists are images, so place each stop at its real position from the map, with the team's local knowledge. Write in the README that the positions were placed by hand until GTFS `stops.txt` replaces them.
- **Departures:** only those between `clock_at_model_zero` and the end of the window (07:30 + 3600 s). For the window 07:30–08:30 that's about 4 buses per line and direction.

**Model:** Opus 5.5, effort **medium**, normal mode. Placing stops needs judgement: check every stop against the map with Valeri.

### 4.2 `packages/simulation/src/simulation/transit.py` (Tue, the main piece)

New module, no change to the car path. **Model:** Opus 5.5, effort **high**, plan mode first, then auto-accept edits. This is the core logic, and honesty depends on it.

| Function | What it does |
|---|---|
| `load(path) -> Transit` | Read and validate `transit.json` (dataclasses). Unknown fields or times outside the window → error, not skipped. |
| `place_stops(net, transit) -> dict[stop_id, Placement]` | lon/lat → `net.convertLonLat2XY` → nearest **bus-allowed** lane within 30 m (`net.getNeighboringLanes`). Placement = lane id, position, `busStop` of 15 m. A stop with no lane within 30 m → `TransitError` naming the stop. |
| `write_stops(placements, out_dir) -> "busstops.add.xml"` | SUMO `<busStop id lane startPos endPos/>`. |
| `bus_trips(net, transit, placements, settings) -> (trips_xml, missed)` | One `<trip type="bus" depart=…>` per departure with `<stop busStop=… duration=dwell/>` per stop, `<param key="group" value="bus:9:centre"/>`. **Per-stop reachability in the scenario's net** (`net.getShortestPath` between consecutive stop edges): an unreachable stop is **left out of that trip and listed in `missed`**, never silently dropped. If the first or last stop is gone, the bus is unroutable. |
| `bus_vtype()` | `<vType id="bus" vClass="bus" length="12" accel="1.2" decel="4" maxSpeed="13.9"/>` (assumed, in the README). |
| `summarize(outcomes, transit, missed, net) -> dict` | The `transit` block of §3: per line, the counts (via `accounting.classify` on the bus trips only), mean and P90 (`percentile_nearest_rank`), stops served or missed, `detour_m`, geometry from the routed edges converted to lon/lat. |

**Wiring into `pipeline.run_scenario`** (small, guarded):
- `NetworkSource` gets an optional `transit: Path | None = None`; `files()` includes it only when set.
- In `run_scenario`, if `source.transit`: place stops on the **scenario** net, write `busstops.add.xml` and `buses.trips.xml`, and pass `trips,buses.trips.xml` to duarouter (`--route-files`) and the stops file to SUMO (`--additional-files`).
- **Car accounting stays cars only:** `read_expected_trips(source.trips)` as today. Buses are classified separately: `classify(bus_expected, routed_ids, tripinfo, end)`.
- `ScenarioResult` gets `transit: dict | None = None`, and `to_dict` includes it only when set.
- Quality: a missed stop or a bus that didn't arrive adds a quality reason (`bus_missed_stop`, `bus_incomplete`), so such a C is never recommended.

**Tests** (`packages/simulation/tests/test_transit.py`), written by a **Sonnet 5.5 subagent, effort medium**, while the main session writes the module:
1. Toy grid, one line with 3 stops: A all served, times present, counts add up.
2. Close an edge on the line with a detour possible: the bus arrives, `detour_m > 0`, all stops served.
3. Close the edge a stop sits on, with no other way to it: that stop is in `missed`, the bus still arrives, `missed_stops = 1`, quality fails.
4. Same `transit.json` in A/B/C → same `expected` per line.
5. **The switch:** `run_scenario` without `transit` gives byte-identical `result.json` metrics to `main` (regression guard for rule 1).
6. Меден рудник with 9 and Б12 (`REQUIRE_SUMO=1`): A and B both run, nobody unroutable.

**Done when:** `pytest` passes with `REQUIRE_SUMO=1`, and test 5 proves no car number changed with the switch off.

### 4.3 GTFS → `transit.json` (Wed; real file Thu)

**File:** `packages/simulation/src/simulation/transit_gtfs.py`, run as `python -m simulation.transit_gtfs <gtfs.zip> data/regions/meden-rudnik`.
- Read `routes.txt`, `trips.txt`, `stop_times.txt`, `stops.txt`, `calendar.txt` with `csv` from the zip (stdlib, no SUMO `gtfs2pt`: that also generates its own routes, and we route stop to stop in each scenario).
- Keep a weekday service, the trips whose stops fall in the study area's bbox, and departures inside the window. Use `stop_times` for the time each bus **enters** the area, which replaces `enter_offset_s`.
- Write `transit.json` with `source.kind = "gtfs"` and the feed's `feed_info.txt` version and date.
- **Fixture:** `packages/simulation/tests/fixtures/gtfs-mini/`, a 2-stop, 1-route feed **made up for the test** and labelled so in its README. It never appears in the app.
- **Raw GTFS is not committed.** It goes in `data/regions/meden-rudnik/raw/` (gitignored); the README notes the source, the date and the terms.

**Model:** Sonnet 5.5, effort **medium**. It's a well-defined parser. Opus reviews the diff.

### 4.4 Worker and API wiring (Wed; shared, Iveta reviews)

| Where | Change |
|---|---|
| `apps/api/src/mova_api/regions.py` `region_config` | If `transit.json` exists: add `{"role": "transit", ...}` to `config["inputs"]`, plus `config["transit"] = {"lines": [...ids]}`. Without the file, nothing changes. |
| `apps/api/src/mova_api/public.py` `RegionOut` | `has_transit: bool`, so the site knows whether to show the switch. |
| `apps/api/src/mova_api/public.py` `ExperimentIn` | `with_buses: bool = False`. If true and the region has no transit → 422 „Районът няма данни за автобусите“. |
| Job creation (`queue` / `search.py`) | `settings.transit = true` and the transit input are added **only when `with_buses`**. Without it, jobs are byte-identical to today's. |
| `apps/worker/src/mova_worker/job.py` `run` | `NetworkSource(net, trips, transit=inputs.get("transit") if settings.get("transit") else None)`; `"transit.json"` and `buses.trips.xml` / `busstops.add.xml` in the artifact list. The result entry carries `transit`. |
| `apps/api/src/mova_api/comparison.py` `build` | Pass `scenario["transit"]` through; add `comparisons[i].transit` (§3); the three new rule checks. |
| `simulation/variants.py` `judge` | A candidate with `bus_missed_stop` → **rejected**, reason „кара автобус да пропусне спирка“ (decision 0003 style). |
| `apps/api/tests/test_comparison.py`, `test_experiments.py` | With buses: transit appears and rules pass. Without: the document equals today's. Mismatched transit → `ComparisonProblem`. |

**DB:** no migration needed. `with_buses` lives in the experiment's `plan` jsonb.

**Model:** Opus 5.5, effort **high** for `comparison.py` and `job.py` (the contract boundary). A **Sonnet subagent** writes the API tests.

## 5. Iveta: product and UI

All in `apps/web/src/`. Build against `packages/contracts/examples/comparison.transit.example.json` from Tue morning; that file is the contract. Don't wait for the simulation.

| Task | Files | Notes |
|---|---|---|
| **Types** | `comparison.ts` | `TransitBlock`, `TransitLine`, `TransitChange` exactly as in §3; `transit?:` optional on `ScenarioResult` and `Comparison`. |
| **Map layer** | `MapView.tsx` | Two sources: line geometries (`line-dasharray`, one colour per line, the label „9“ or „Б12“ along the line) and stops (circles, name in a popup). A missed stop is drawn crossed out in the warning colour. The layer exists only if the current scenario has `transit`. |
| **„Градски транспорт“ panel** | new `TransitPanel.tsx`, in the right column under the metrics | Per line and direction: buses arrived/expected (like `TripAccounting`), mean time and change against the base („+38 сек спрямо B“), served stops, detour in metres. Text such as „линия 9 към центъра: +38 сек, всички спирки обслужени“. `null` → „—“, never 0. |
| **Source and assumptions** | `TransitPanel.tsx`, `DataPanel.tsx` | Show `source.label`, `attribution` (required by their CC BY terms), „спирка 20 сек (допускане)“ and „07:30 = начало на модела (допускане)“. |
| **Switch** | `RunPanel.tsx`, `runs.ts` | Checkbox „С автобуси (линии 9 и Б12)“, sending `with_buses: true`. Hidden if the region has no transit (the API's region info gets `has_transit`; Valeri adds it in §4.4). |
| **Missed stops** | `TransitPanel.tsx`, `ResultPanels.tsx` | A warning panel like the quality check: „Вариантът кара линия 9 да пропусне спирка ул. …“. |
| **Legend** | `Legend.tsx` | Bus line and stop symbols, shown only with buses. |
| **Share view** | check `SharePanel` and guest mode | A shared run with buses shows the same layer and panel. |
| **e2e** | `apps/web/e2e/main-flow.spec.ts` | A second test: tick „С автобуси“ → run → the panel shows both lines with arrived = expected. |

**Models for Iveta's agents:**
- Main session: **Opus 5.5, effort medium**, for the panel and map design decisions.
- **Sonnet 5.5 subagent, effort low–medium:** types, legend, and the e2e test.
- **Haiku 5.5 subagent (Explore), effort low:** "where is X used" searches across `apps/web`.

**Done when:** `npm run build`, `npm run lint` and the e2e test pass. The panel looks right on a phone (no horizontal scroll), and a run *without* buses looks exactly like today.

## 6. How to run the agents

Each person runs **one main Claude Code session** in their own **git worktree**, so the two never touch the same checkout:

```bash
git fetch && git worktree add ../mova-buses-sim -b feat/buses-sim origin/main    # Valeri
git worktree add ../mova-buses-ui -b feat/buses-ui origin/main                   # Iveta
```

Inside a session, hand side work to subagents through the Agent tool, choosing the model and effort per task:

| Work | Model | Effort | Mode | Why |
|---|---|---|---|---|
| Contract (§3), `transit.py`, `comparison.py`, `job.py` | Opus 5.5 | high | **plan mode** first, then accept edits | The honesty rules live here; mistakes are expensive. |
| Panel and map design, wiring decisions | Opus 5.5 | medium | accept edits | Judgement, but less risk. |
| Tests, GTFS parser, TypeScript types, e2e test | Sonnet 5.5 | medium | accept edits, `isolation: worktree` for big test files | Well-specified; Opus reviews the diff. |
| Searches ("where is `closed_edges` read?"), log reading | Haiku 5.5 (Explore agent) | low | read-only | Cheap and fast; only the conclusion comes back. |
| Final review before each PR | Opus 5.5, `/code-review high` | high | read-only | Catch bugs before the other person reviews. |

Practical rules:
- **Subagents report back; the main session decides.** Never let two agents edit the same file at once.
- **One PR per piece, small:** contract → transit data → `transit.py` → wiring → GTFS; map → panel → switch → e2e. The other person reviews each one, as AGENTS.md requires.
- **Before saying "works":** run it. The tests and a local end-to-end run (API + Postgres + worker, as in the README) count; "the agent said so" doesn't.
- **Both of you must be able to explain the code at the defence.** Ask your agent to walk you through each merged PR in plain words.

## 7. Deploy (Thu, Valeri)

1. Merge everything to `main` after review, including **#101**, which brings `deploy/push.sh` and the server fixes.
2. `bash deploy/push.sh ubuntu@130.61.118.196 ~/.ssh/mova_server mova-app.tech`. This copies the code and `transit.json`, rebuilds, keeps the database and tokens, and re-registers the region (`setup-server.sh` step 5), so the region picks up the transit input.
3. Check: one run **without** buses gives the same numbers as before; one run **with** buses shows both lines.

## 8. Honest limits (on screen and in the documentation)

- **Timetable = plan,** not observed buses. Real-time positions aren't used in the simulation.
- **Assumed:** dwell time (20 s), bus acceleration, and 07:30 as model time 0. Stop positions are placed by hand until GTFS.
- **Few buses** (about 4 per line and direction per hour), so mean times are noisy. Show the counts next to every mean.
- **Buses change car results slightly,** because they take road space. That's why buses are a separate run, compared only with runs that also have buses. Input hashes already prevent mixing them.
- **Not modelled:** passengers, boarding, crowding, bus lanes.

## 9. If something goes wrong

| Problem | What we do |
|---|---|
| GTFS doesn't arrive | Timetable data, labelled. Still real and official. |
| GTFS arrives but is messy | Keep the timetable data, and say the GTFS is being processed. |
| A stop can't be placed on a bus lane | Fix its position by hand, or drop that stop **and say so in the README and the result**. |
| Buses cause teleports or gridlock in A | That's a finding, not a bug to hide. Check the vType and departure times; if it isn't solved by Wed 20:00, buses go into the demo as the next step. |
| Not done by Thu 18:00 | Hide the switch (one line in `RunPanel`). The demo is exactly today's MOVA. In the defence: "Bus lines are implemented on a branch; real GTFS from БургасБус arrived this week." |
