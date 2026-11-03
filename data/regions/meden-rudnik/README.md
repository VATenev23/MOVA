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

## Still to verify on site

- [ ] Петрова нива really fills up in the morning toward Георги Попаянов.
- [ ] One-way direction, 2 lanes, and the traffic lights match OSM.
- [ ] A safe place to film the Петрова нива / Георги Попаянов junction.

_Map data © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright)._
