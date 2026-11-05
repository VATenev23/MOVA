# two-routes fixture

Synthetic test network for Stage 0. Not Burgas, not real traffic.

```
                P
                ^ spur (30 km/h)
                |
W --in--> X --main_a--> M --main_b--> Y --out--> E      50 km/h
          \                          ^
           detour_a --> S --> detour_b                  30 km/h
```

All edges are one-way, single-lane. Demand (`trips.xml`): 200 trips `in → out` (one every 3 s) and 20 trips `in → spur` (one every 30 s) during the first 10 minutes.

Closing `main_a` (scenario B) tests the three cases from brief §19:

- **baseline**: every trip has a route
- **detour**: `in → out` trips must use the slower detour
- **fully cut route**: `spur` can only be reached through `main_a`, so those 20 trips have no route and must be counted as unroutable, not dropped
