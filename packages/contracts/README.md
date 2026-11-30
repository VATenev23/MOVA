# packages/contracts

Shared data shapes between the simulation side (Python) and the web app (TypeScript). **Shared area:** change only with agreement between Valeri and Iveta, in its own PR, before building on it (AGENTS.md, PLAN.md "contracts first").

## Comparison (draft v1, for agreement)

[`comparison.schema.json`](comparison.schema.json) (JSON Schema 2020-12) describes the A/B/C results of one experiment. It is both:

- the response of `GET /api/experiments/{id}/comparison`, and
- the format of fixture files the web app reads before the API exists.

[`examples/comparison.stage0.json`](examples/comparison.stage0.json) is a real Stage 0 run (`runs/stage0/20261103T141904791422Z`, commit 6c82e6c) rewritten in this shape. Every number is copied unchanged; only names and structure differ.

### Rules the schema can't check

The consumer must still check these, and refuse the data otherwise:

- In every group, `arrived + running + not_departed + unroutable + missing == expected`.
- `quality.passed` is true exactly when `quality.reasons` is empty.
- A, B and C use the same trips: every scenario's `groups.all.expected` is equal.

### Emissions and the morning in 10-minute steps (addition to v1)

Proposed on 23 Nov. Both are **optional**, so every existing v1 file stays valid and `schema_version` stays 1.

```json
{
  "key": "B",
  "emissions": {"co2_kg": 210.4, "fuel_l": 89.6, "vehicle_km": 1390.2,
                "emission_class": "HBEFA4/PC_petrol_Euro-4", "is_lower_bound": false},
  "time_profile": [
    {"begin_s": 0, "end_s": 600, "departing": 151, "arrived": 151, "mean_time_s": 148.3},
    {"begin_s": 600, "end_s": 1200, "departing": 149, "arrived": 149, "mean_time_s": 171.0}
  ]
}
```

- **`emissions`** is SUMO's estimate (HBEFA, its default passenger car), not a measurement.
  - It covers every vehicle, unfinished ones included.
  - `is_lower_bound` is true when some trips didn't finish or teleported: their emissions are only partly counted, so a lower number then doesn't mean cleaner.
  - Fuel is converted from mass with petrol at 0.745 kg/l.
- **Per street:** `streets.features[].properties.scenarios[key].co2_kg` is the CO₂ estimate on that edge for the whole run.
- **`time_profile`** groups the expected trips by when they **wanted** to leave, in 10-minute steps. For each step it gives how many arrived and their mean time. `mean_time_s` is `null` when none arrived (null is not 0).

**Rules the schema can't check:**
- the steps' `departing` add up to `groups.all.expected`;
- their `arrived` add up to `groups.all.arrived`.

### Scenario C: interventions (addition to v1)

Agreed in the D2 review (#50). A **C** scenario is B plus catalog interventions from [`docs/decisions/0002-intervention-catalog.md`](../../docs/decisions/0002-intervention-catalog.md). The closure stays in `closed_edges`, and the catalog items go in `interventions`:

```json
{
  "key": "C",
  "label": "Петрова нива closed + C1a",
  "closed_edges": ["332219043#0"],
  "interventions": [
    {
      "id": "C1",
      "variant": "a",
      "label": "Временен светофар на Петко Росен / Георги Попаянов",
      "changes_routes": false,
      "edge_ids": ["…"],
      "point": [27.42261, 42.46146]
    }
  ],
  "quality": { "…": "…" },
  "groups": { "…": "…" }
}
```

- `id` and `variant` are the catalog's (C1 + `"a"` = C1a). `variant` is `null` when there is only one.
- `label` is copied from the catalog, so a shared report reads on its own.
- `changes_routes: false` marks the items that only change delays, because routing is fixed before the run (C1, C2, E6). The web app then adds the honest note that the effect may be understated.
- `edge_ids` are the SUMO edges the run changed. `point` is WGS84 `[lon, lat]` for the sign on the map.

**The schema checks two new rules:**

- a `C` scenario has at least one intervention (otherwise it is just B);
- when there is a `C`, `comparisons` contains `{ "base": "B", "variant": "C" }`, because a variant is judged against the closure, not the baseline (brief §4).

A B → C comparison can sit next to A → C; the web app shows C against B.

This is **additive**: `interventions` is optional, so every existing v1 file (the Stage 0 example and the Meden Rudnik fixture) stays valid and `schema_version` stays 1.

**Not in this change (next contract, for "Find variants"):**
- the list of candidates;
- the ones rejected by the reachability check, with their reason;
- results per traffic level (0.8 / 1.0 / 1.2) and per seed.

One comparison file stays A, B and one C, the finalist being looked at.

### What changes compared with today's Stage 0 output

| Today (`result.json` / `comparison.json`) | Proposed | Why |
|---|---|---|
| Two files per scenario, plus `comparison.json` | One file with `scenarios` and `comparisons` | The web loads one thing; the API returns one thing |
| `metrics` | `groups` | It's metrics *per group*; `all` must exist |
| `mean_time`, `p90_time`, `total_time` | `mean_time_s`, `p90_time_s`, `total_time_s` | Units are part of the schema (brief §13.1) |
| `mean_time_change`, `p90_time_change` | `mean_time_change_s`, `p90_time_change_s` | Same |
| `quality.reasons`: English sentences | `[{ "code": "unroutable", "count": 20 }]` | The UI shows them in Bulgarian |
| `teleports` next to `quality` | `quality.teleports` | It's part of the quality check |
| `{"note": "group exists in only one scenario"}` | `{"only_in": "B"}` | Machine-readable |
| `data_level`: `"synthetic fixture"` | `"synthetic_fixture"` | Enum codes without spaces |
| Seed and window only in `manifest.json` | `source.seeds`, `simulation_window` | Needed to rerun and check (brief §13.4) |
| — | `streets` (optional) | Per-street GeoJSON for the map; see below |

### Streets (optional in v1)

The web app can only colour streets and show the A|B swipe once a comparison has `streets`: a GeoJSON `FeatureCollection` in **WGS84**, one `LineString` per SUMO edge. Each street has:

- `edge_id`, `name`, `length_m`;
- `closed_in`: the scenarios where the street is closed;
- per scenario: `vehicles` and `mean_travel_time_s`.

The UI computes the changes. A change is `null` when either side is `null`.

SUMO's coordinates are metric, so they need the network projection (`net.convertXY2LonLat` in `sumolib`) before they go in here. For Gate 1 (Sun Nov 8), the Meden Rudnik comparison needs this part.

### Buses (addition to v1)

Proposed on 30 Nov ([decision 0005](../../docs/decisions/0005-public-transport.md), [plan](../../docs/plans/buses.md) §3). Buses are a switch that is off by default. A run without buses has **no `transit` key at all**, never `null` and never empty. So every existing v1 file stays valid, and `schema_version` stays 1.

- **`scenarios[i].transit`** has:
  - `source`: timetable or GTFS, with its label, the attribution the UI must show, and two **assumptions** the UI must also show: `clock_at_model_zero` (e.g. 07:30) and `dwell_s` (time at a stop).
  - `lines`: one per line **and direction** (`id` such as `9:centre`). Each has bus counts, mean and P90 time through the study area (`null` when no bus arrived), the stops with `served`, `missed_stops`, `detour_m`, and the route's `geometry`.
  - `stops_geojson`: every stop as a `Point`, with the lines that stop there.
- **`comparisons[i].transit`** is variant minus base per line, present only when both scenarios have buses. A time change is `null` when either side is `null`.
- **New quality codes:** `bus_missed_stop` and `bus_incomplete`. A scenario where a bus skips a stop or doesn't arrive fails the quality check, so it is never recommended. The UI needs Bulgarian labels for them.

**Rules the schema can't check** (`transit_problems` in `simulation/contract.py`):
- for every line, `arrived + running + not_departed + unroutable + missing == expected` (the same categories as for cars);
- `missed_stops` equals the number of stops with `served: false`;
- every scenario has the same lines with the same `expected`, because the same buses run in A, B and C;
- line ids don't repeat within a scenario;
- every stop in `lines[].stops` is in `stops_geojson`, and `stops_geojson` names only existing lines;
- `transit` is in every scenario or in none, and a comparison has `transit` exactly when both of its scenarios do, with one entry per line.

**Follow-ups this addition needs:**
- **Web (Iveta, first step):** add `bus_missed_stop` and `bus_incomplete` to `QualityCode` and `QUALITY_LABELS` in `apps/web/src/comparison.ts`. Until then, showing the example's B crashes, because `QUALITY_LABELS[code]` is undefined.
- **API (Valeri, worker and API wiring PR, plan §4.4):** `rule_problems` in `apps/api/src/mova_api/comparison.py` copies these rules, so the same `transit_problems` checks must be added there before any worker returns `transit`.

**[`examples/comparison.transit.example.json`](examples/comparison.transit.example.json) is made up, for building the UI.**
- The A and B car results are the real Меден рудник fixture (`data/regions/meden-rudnik/fixtures/comparison.v1.json`).
- The bus routes follow the real network along the streets of lines 9 and Б12 (Коджакафалията → Петрова нива → Константин Петканов → Дъга, and back).
- **Every bus number, stop name and stop position is invented**, chosen so the UI meets every state: a slower line, a detour, a missed stop, and a bus still running at the end.
- [`make_transit_example.py`](examples/make_transit_example.py) rebuilds it.
- Its `data_level` is `synthetic_fixture`, and its source label starts with „ПРИМЕР“. Never show it as a result.

### Open questions for Valeri

1. **Source of the street numbers.** Are `vehicles` and `mean_travel_time_s` from SUMO `edgeData` the right ones for the colours, or do you prefer `meanSpeed` / `timeLoss`?
2. **Edges.** One feature per SUMO edge, or merge edges by street name? One per edge is simpler and honest; merging hides detail.
3. **Time intervals.** Whole window only in v1, intervals (the brief's timeline) later?
4. **Python side.** Generate Pydantic models from this schema, or write the models by hand and test them against the example?

## Variants (draft v1, for agreement)

[`variants.schema.json`](variants.schema.json) describes the result of one "Find variants" search: every candidate, why some were never run or never recommended, every run, the verdicts and up to three finalists. The rules behind it are in [decision 0003](../../docs/decisions/0003-find-variants.md). The search writes it as `variants.json` (`python -m simulation.find_variants`). Later, `GET /api/experiments/{id}/variants` would return the same shape.

[`examples/variants.meden-rudnik.json`](examples/variants.meden-rudnik.json) is a real search on Meden Rudnik: 9 candidates, 45 simulations, working model.

What the web app can show from it:

- **Form / progress (#28):** `candidates` (with Bulgarian labels and `changes_routes`) and `rejected_before_running` with the reason. `traffic_levels` gives the trip counts.
- **Finalist cards (#29):**
  - `finalists`, each with:
    - its `labels`;
    - `mean_change_s` and `worst_group_change_s` against B (with `worst_group`);
    - `faster_in_runs` of `compared_runs`;
    - `confirmed` / `rerun_failures`.
  - When `faster_in_runs < compared_runs`, say that the gain is within seed-to-seed variation.
  - When a finalist has an item with `changes_routes: false`, show the note from `limits`.
- **Why not the others:** `stage1` gives every candidate's verdict: `why_invalid` (never recommended), `dominated_by` ("B" means doing nothing is at least as good), or finalist.
- **Out of range:** `out_of_range` lists traffic levels where B itself failed. Show them as "outside the model's working range", not as a failure of the candidates.

### Rules the schema can't check

The search refuses to write a file that breaks these (`find_variants.variant_problems`):

- `valid` is true exactly when `why_invalid` is empty, and an invalid candidate has no scores.
- Every finalist was valid and not dominated in stage 1.
- A finalist marked `confirmed` is valid after the reruns.
- Every run belongs to A, B or a listed candidate.

## Endpoints the web app needs first (week 2)

From brief §13.2. Week 2 builds these in this order:

| Endpoint | Returns |
|---|---|
| `POST /api/auth/login`, `GET /api/me` | Session cookie (HttpOnly), current user |
| `GET /api/regions/{id}/network` | Street GeoJSON (WGS84) for the base map layer |
| `POST /api/experiments` | `202 Accepted` + experiment id; the work runs on workers |
| `GET /api/experiments/{id}` | Status and progress: jobs done / total |
| `GET /api/experiments/{id}/comparison` | The comparison above |

## Checking a file against the schema

Any JSON Schema 2020-12 validator works. With Python:

```powershell
python -m pip install jsonschema
python -c "import json, jsonschema; jsonschema.validate(json.load(open('packages/contracts/examples/comparison.stage0.json', encoding='utf-8')), json.load(open('packages/contracts/comparison.schema.json', encoding='utf-8')))"
```

No output means the file is valid.
