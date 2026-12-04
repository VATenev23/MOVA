# Meden Rudnik: study area

**Decision D1 (2 Nov 2026):** close **Петрова нива** between **Константин Петканов** and **Георги Попаянов** ([OSM way 332219043](https://www.openstreetmap.org/way/332219043)). Machine-readable version: [`region.json`](region.json). Discussion: issue #2.

## Why this street

Most residents work in or past the centre, so in the morning traffic flows out of the district toward the centre, and back around 17:00. We ranked streets with an OSM-based estimate (below). Петрова нива is the busiest street that can still be closed with **two** detours left:

| | |
|---|---|
| Section | 346 m, one-way toward the centre, 2 lanes |
| Estimated morning load | ~31% of all home → centre trips from the district |
| Detour 1 | 872 m via Дъга, Петко Росен, Константин Петканов, Георги Попаянов |
| Detour 2 | 996 m via Константин Петканов, Георги Попаянов |
| Traffic lights nearby | 3 (Петрова нива, бул. Коджакафалията) |

Rejected options:
- бул. Захари Стоянов (~97%) and Георги Попаянов near the exit (~51%): no second detour.
- Въстаническа (~5%) and Миньорска (~3%): too little morning traffic for variants to differ.
- The southbound carriageway of бул. Коджакафалията: busy only in the evening, and the first version models the morning.

## Study area (preliminary)

About 1 × 1 km around the section (bbox in `region.json`). It contains both detours with 100–200 m of margin, so the network is not cut tight around the closure (brief §6.1). It will be revisited after the import (#9), once we know how long a simulation takes.

## How the morning load was estimated

This is an assumption for **ranking streets**, not a measurement. Buildings and roads come from OpenStreetMap, downloaded 2 Nov 2026 for the box 27.396–27.436 E, 42.437–42.477 N.

- Homes per building = footprint × floors ÷ 70 m². Floors come from OSM when tagged. Otherwise apartments get 6 (the median of tagged blocks), houses 2, untagged buildings of 40–300 m² get 2, larger ones 4, and anything under 40 m² is ignored. Result: 703 buildings, ~28,800 homes.
- Every home sends one trip toward the Burgas centre (42.4950 N, 27.4710 E) by the fastest route. Speeds come from `maxspeed` or the road class.
- A street's load = the homes whose trip passes along it.

Plan: use this as the first demand assumption, then check it with counts. The single most useful spot to film is the **Петрова нива / Георги Попаянов** junction.

## Running the area in SUMO (#9)

```powershell
.venv\Scripts\python -m simulation.region data/regions/meden-rudnik
```

The first run downloads the OSM extract (`osm_extract` in `region.json`, ~4 MB) into `raw/`. It is **pinned to `snapshot` = 5 Nov 2026 07:42 UTC** and fetched through Overpass as the map was at that moment, so every machine gets the same input. On 11 Nov someone in OSM edited Георги Попаянов at the Петрова нива junction, and a download of today's map no longer fits `network-fixes.json` (#97). The Overpass snapshot gives the same nodes and ways (ids and versions) as the 5 Nov download, and the same network, trips and results, checked on 29 Nov. Remove `snapshot` to use today's map; the fixes and every number would then need checking again. Every run then:

1. converts the study area with `netconvert`, using [`data/sumo/bg-urban.typ.xml`](../../sumo/bg-urban.typ.xml) (urban speeds of 50 km/h instead of SUMO's rural defaults), and writes `generated/osm.net.xml`;
2. applies [`network-fixes.json`](network-fixes.json) with `netconvert` and writes `generated/base.net.xml`;
3. finds the SUMO edges of the closed way 332219043. Today that is one edge, `332219043#0` (332 m, 2 lanes), and the run's `manifest.json` records it;
4. builds the assumed demand and writes `generated/trips.xml`;
5. runs A (baseline) and B (Петрова нива closed) with identical trips, into `runs/meden-rudnik/<time>/`.

`raw/`, `generated/` and `runs/` are not committed. A run records the OSM download time and hash, every input hash, the fixes and the timings.

### The network

The import keeps roads from `residential` up to `primary`, inside the study area. That gives 190 edges, 10 named streets and 2 traffic lights: бул. Коджакафалията × Апостол Войвода / Тракиец, and бул. Коджакафалията × Петрова нива (added by a fix, below). Traffic enters and leaves at about 20 dead ends on the edge of the area.

OSM has more traffic signals than SUMO keeps: `--tls.discard-simple` drops pedestrian-only signals, which is what we want, but it also dropped the junction light at бул. Коджакафалията × Петрова нива. That one is added back by a fix. Checking the lights on site is still open.

Fixes so far, with the reason for each in `network-fixes.json`:

- The traffic light at бул. Коджакафалията × Петрова нива (OSM node 12785166858) is added back. The real timing is unknown, so it is **actuated**: each phase gets 5–50 s of green depending on the cars waiting. With netconvert's default fixed-time program instead, the baseline no longer finished (mean 308 s, 3 trips unfinished).
- Two OSM ways that duplicate the end of Георги Попаянов are removed. They made parallel 0–6 m edges next to the Петрова нива junction.
- About 20 m of Георги Попаянов between Петрова нива and the 4-lane section get 2 lanes per direction instead of 1. This is an assumption: the way has no `lanes` tag.

### The demand

The demand follows the same homes → centre assumption as the ranking above, now turned into trips:

- Every home in the wider OSM extract is routed to the centre.
- A home **inside** the study area starts on the nearest road (never on Петрова нива itself) and leaves where its route crosses the edge of the area.
- A home **outside** whose route passes through the area enters and leaves at the crossing points. This is through traffic.
- Departures are spread at random (seed 42) over the first 40 minutes. The simulation runs for 60 minutes.

Every estimated home is counted in the run's `demand.json`. Of 28,840 homes, 13,508 are simulated. The rest:

- 13,741 have routes that miss the area;
- 693 are inside the area with no route out;
- 898 have a route that leaves the clipped network and comes back, so the pair has no path in the baseline. These are left out of the demand, not counted as unroutable in B.

**Demand level.** We don't know how many cars leave per home in the morning, so we tested several levels:

| Cars per home per hour | Trips in 40 min | A | B |
|---|---|---|---|
| 0.05 | 450 | all arrive, no teleports | all arrive, no teleports |
| **0.1** | **901** | all arrive, no teleports | all arrive, no teleports |
| 0.15 | 1,351 | 9 teleports | 16 teleports |
| 0.2 | 1,801 | 34 teleports, 14 unfinished | 59 teleports, 261 unfinished |

Above 0.1 the baseline already jams. Cars on side streets wait too long to turn onto main roads, and northbound Георги Попаянов queues while it gives way to Петрова нива. Real streets don't gridlock every morning, so we use **0.1**, the highest tested level with a clean baseline. The home estimate probably overcounts, because untagged buildings include shops and garages, and that is another reason to stay low. Counts will replace this number.

### First result (working model, not measured traffic)

Run on 7 Nov 2026 with SUMO 1.28.0 and 901 trips, with the traffic light at Коджакафалията × Петрова нива. Both scenarios pass the quality check, and every trip arrives.

| | A | B (Петрова нива closed) | Change |
|---|---|---|---|
| Mean trip time | 142.9 s | 161.6 s | +18.6 s |
| P90 trip time | 193.2 s | 256.0 s | +62.8 s |

The change is not the same for everyone:

- From бул. Коджакафалията S to Георги Попаянов N (288 trips, the ones that used Петрова нива): mean +51 s.
- From the south and west side streets toward Георги Попаянов N: mean +44 to +52 s.
- Northbound Георги Попаянов through traffic (100 trips): mean −29 s, because it no longer gives way to Петрова нива.

Before the light was added (3 Nov), the closure cost +13.5 s mean and +37.5 s P90. The light makes A a little faster and B slower: with it, the Петрова нива traffic also waits at the boulevard.

**Run time:** about 2 s for the network and demand, and about 1.5–1.7 s per scenario (real time, on Valeri's PC). Running the same inputs again gives the same comparison.

## Interventions (scenario C, #14)

`interventions.json` is the D2 catalog ([decision 0002](../../../docs/decisions/0002-intervention-catalog.md)) in a form the code reads: C1a, C1b, C2, C3 and C4, with places as OSM nodes and ways. Add one (or an allowed pair) on top of the closure:

```
python -m simulation.region data/regions/meden-rudnik --intervention C1a
python -m simulation.region data/regions/meden-rudnik --intervention C1b --intervention C3
```

The run adds scenario C, compares C with B (`comparison.B-C.json`) and writes the table of SUMO edges each item changed (`C/interventions.json`). Each change is checked in the patched network before SUMO runs; for C1, SUMO's switch log is checked afterwards to confirm the light ran our program. `comparison.v1.json` keeps A and B only until the scenario C contract (#52) is merged.

- C1 and C2 change delays only (routes are fixed before the run), so they may understate how many drivers would avoid them.
- **C2 + C4 are not combined** (decided Nov 5): C2 gives right of way along a path that starts with the left turn C4 bans. That leaves 4 pairs, so 9 candidates with the core items.
- E5 and E6 aren't built yet (extras, only if the core works by Gate 3).

## Bus lines (decision 0005)

`transit.json` holds lines **9** and **Б12** through the study area, in both directions ([decision 0005](../../../docs/decisions/0005-public-transport.md), [plan](../../../docs/plans/buses.md) §4.1). Buses are a switch that is off by default: without it, nothing here is used, and every number above stays as it is.

**Where each part comes from:**

| Part | Source |
|---|---|
| Weekday departures from both terminals | burgasbus.info timetables ([9](https://burgasbus.info/burgasbus/?page_id=6799), [Б12](https://burgasbus.info/burgasbus/?page_id=6800)), read 30 Nov 2026 |
| Stops, their order and codes (3А/3Б, М11А/Б, М12А/Б) | the official stop lists on the same pages (published as images, read by the team on 30 Nov) |
| Stop positions | OpenStreetMap platform nodes with the same names, one per side of the street, matched to the direction by hand |
| Streets the buses take | the official street lists. On the network they become Петрова нива → Константин Петканов → Дъга → Апостол Войвода toward the centre, and back the same way. The closed section of Петрова нива is on none of them. |

**Stops inside the study area:**

| Line, direction | Enters from | Stops | Leaves toward |
|---|---|---|---|
| 9 към центъра | Коджакафалията, from Захари Стоянов (north-west) | Резвая 3Б → бл. 446 М11А → Петко Росен М12А | Апостол Войвода (north) |
| Б12 към центъра | Коджакафалията, from the terminal (south) | бл. 446 М11А → Петко Росен М12А | Апостол Войвода (north) |
| 9 към Меден рудник | Апостол Войвода (north) | Петко Росен М12Б → бл. 446 М11Б → Резвая 3А | Коджакафалията (north-west) |
| Б12 към Меден рудник | Апостол Войвода (north) | Петко Росен М12Б → бл. 446 М11Б | Коджакафалията (south) |

Б12 doesn't stop at Бадемите (it isn't on its official list). Its next stop south, бл. 457, is just outside the study area.

**Assumptions** (shown with every bus result):
- **Model second 0 = 07:30**, so the window is 07:30–08:30.
- **Time from the terminal to the study area:** the pages give no times between stops. So each bus enters the area `segments × 90 s` after leaving the terminal, where a segment is one stop-to-stop step in the official list:

  | Line, direction | Segments | Offset |
  |---|---|---|
  | 9 към центъра | 10.5 | 945 s |
  | Б12 към центъра | 1.5 | 135 s |
  | 9 към Меден рудник | 14.5 | 1305 s |
  | Б12 към Меден рудник | 21.5 | 1935 s |

  GTFS `stop_times` will replace this.
- **20 s at each stop.**
- The departures are copied in full (06:00–09:30). The simulation keeps those that enter the area inside the window: **18 buses** (9 към центъра 5, Б12 към центъра 4, 9 към Меден рудник 5, Б12 към Меден рудник 4).

**From GTFS.** When БургасБус's GTFS feed arrives, put the raw file in `data/regions/meden-rudnik/raw/` (gitignored, never committed) and run, from the repo root:

```
python -m simulation.transit_gtfs data/regions/meden-rudnik/raw/<feed>.zip data/regions/meden-rudnik --date 2026-12-07 --out data/regions/meden-rudnik/raw/transit.gtfs.json
```

Write the output into `raw/` too, **not** over `transit.json`. The feed came on 4 Dec 2026 under a confidentiality declaration: it and anything derived from it (codes, names, times) stay off GitHub. The committed `transit.json` stays the hand-typed version from the official pages. To run with the feed, pass `raw/transit.gtfs.json` as the transit file.

The current `transit.json` is the template: it keeps the lines, their directions and where each one enters and leaves the area. The feed replaces the stops (codes, names and positions instead of the OpenStreetMap nodes) and the times: each departure becomes the bus's time at the **first stop in the study area** (`stop_times`), so `enter_offset_s` is 0 and the 90 s per segment rule disappears. The model starts each bus at the area's edge at that time, so it reaches its first stop a little **later** than the real bus: by the time it takes from the edge to that stop, up to about a minute for Б12 coming from the south (about 450 m to бл. 446). A line with no trips on the chosen day is an error; routes of the feed that pass the area but aren't in the template, trips that don't pass it, and trips after 24:00:00 are listed on stderr, not added or dropped quietly. Trips whose stops in the area differ from the line's usual ones, or whose direction can't be told, are left out, not given the usual stops. Every left-out trip is also counted in `source.conversion_notes` of the new `transit.json`. Without `--date` the converter uses today's date, and `--out` writes somewhere else than over `transit.json`. The table above and the assumptions below describe the hand-typed version.

Two things the feed changed (4 Dec 2026):
- **Stop positions.** The feed puts some platforms on the wrong side of the road or both directions on one point (М12А and М12Б are 0.5 m apart). When a feed stop is within 30 m of the template's OpenStreetMap platform with the same code, the converter keeps the platform's position and names it in `source.stop_positions`; codes, names and times stay the feed's. Codes are matched with Latin look-alike letters read as Cyrillic (the feed writes `3A` with a Latin A), and the output keeps the code as the feed wrote it.
- **The end of the window.** The feed has Б12 към Меден рудник entering at 08:27, 3420 s into a 3600 s run. It needs about 180 s, so in some seeds it is still running when the run stops, and the scenario fails the bus check (`bus_incomplete`) even in A. That is the window's edge, not the network: read the failure reasons before reading it as a problem with the closure.

**Reading the results:** `detour_m` is the route length in the scenario minus the route length in A. When a stop is missed, the buses skip it, so the route can get shorter and `detour_m` negative. Always read it together with the missed stops.

**Notes from the official pages:**
- Line 9's runs from Славейков marked * run as **line 91** on school days. Inside the study area, 91 uses the same streets and stops, so they are counted as line 9.
- Runs marked * or ** skip ул. Босна, which is outside the study area.
- Lines 91 and 92 have no timetable of their own.
- The pages give no validity date.

## Still to verify on site

- [ ] Петрова нива really fills up in the morning toward Георги Попаянов.
- [ ] One-way direction, 2 lanes, and the traffic lights match OSM.
- [ ] A safe place to film the Петрова нива / Георги Попаянов junction.
- [ ] Who gives way at Петрова нива / Георги Попаянов (the model: Георги Попаянов from the south yields), and whether there is a traffic light.
- [ ] Георги Попаянов has 2 lanes per direction between Петрова нива and the 4-lane section (fix in `network-fixes.json`).
- [ ] Which traffic lights exist around Петрова нива and бул. Коджакафалията (OSM tags more than SUMO kept). Especially: is бул. Коджакафалията × Петрова нива a light, and what are its phases (the model guesses with an actuated light)?

_Map data © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright)._
