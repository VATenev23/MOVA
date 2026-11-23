# Meden Rudnik fixtures

Files the web app can read before the API exists. Each one is a real run's output, copied without changes. Nothing is rounded or edited by hand.

## `comparison.v1.json`

A (baseline) vs B (Петрова нива closed), in the shape of [`packages/contracts/comparison.schema.json`](../../../../packages/contracts/comparison.schema.json).

| | |
|---|---|
| Data level | `working_model`: real OSM map, **assumed** traffic (homes → centre, 0.1 cars per home per hour). Not measured. |
| Run | `20261123T130514856254Z`, commit `6e72485`, SUMO 1.28.0 (with the traffic light at Коджакафалията × Петрова нива). Travel numbers identical to the earlier run `20261107T195528619342Z`; this one adds emissions and the 10-minute profile |
| Trips | 901, identical in A and B; every one arrives in both |
| Streets | 180 SUMO edges, WGS84, with `vehicles`, `mean_travel_time_s` and `co2_kg` per scenario |
| Emissions | SUMO's estimate (HBEFA4 petrol Euro-4): A 271.4 kg CO₂, B 314.0 kg (+42.6 kg). Not measured; see the contract README |
| Time profile | trips by desired departure in 10-minute steps: B's mean goes 148 → 162 → 177 → 158 s while A stays at 136–147 s |
| Closed in B | edge `332219043` (Петрова нива, 329 m) |

How to make it again (see [`../README.md`](../README.md)):

```powershell
.venv\Scripts\python -m simulation.region data/regions/meden-rudnik
copy runs\meden-rudnik\<run>\comparison.v1.json data\regions\meden-rudnik\fixtures\
```

With the same OSM download, the numbers come out the same. A new OSM download can change them, because the map changes. The file records the OSM hash in `source.input_hashes["osm.xml"]`.

Notes for the map:

- `vehicles` counts every car that drove on the edge: it entered the edge or started on it.
- `mean_travel_time_s` is SUMO's mean time to pass the edge. It is `null` when no car used the edge, and `null` is not 0.
- 70 edges have no cars in either scenario: side streets that no estimated route uses. Draw them as "no data", not as "no change".
- Two-way streets have two features, one per direction (edge ids `X` and `-X`), on the same line.

_Map data © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright)._
