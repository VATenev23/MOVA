# 0001: Real network from OSM, demand from homes → centre

**Date:** 3 Nov 2026 · **Issue:** #9 · **Owner:** Valeri

## Decision

- **Network:** each run converts the OSM extract with `netconvert` and a Bulgarian urban type map (`data/sumo/bg-urban.typ.xml`, 50 km/h). Import errors are fixed in `data/regions/<id>/network-fixes.json`, which `netconvert` applies. A fix names OSM ways and nodes, never SUMO edge ids: `netconvert` renumbers `<way>#<n>` whenever the import changes.
- **Closures:** a closure is given as an OSM way. The run turns it into SUMO edge ids and writes them in its manifest (brief §7, the table from map section to edges).
- **Demand:** every home in a wider OSM extract is routed to the centre. Only the part of each route inside the study area becomes a trip: start inside or at an entry point, end at an exit point. Every home is counted in `demand.json`, including the ones not simulated.
- **Demand level:** 0.1 cars per home per hour. It is the highest tested level at which the baseline runs with no teleports (see the region README). It is an assumption, recorded in `region.json` and in each manifest, until counts exist.

## Why

- The brief asks for repeatable fixes (§6.5) and identical demand for A/B/C (§7). With the wider extract, through traffic that crosses the area is included, not just local homes.
- SUMO's default OSM types are rural (100 km/h on secondary roads). With them the results were not believable.
- At 0.2 cars per home per hour the baseline gridlocked. A baseline that is already broken can't show what a closure changes.

## Not done yet

- Traffic lights and priorities are SUMO's guesses from OSM. They are checked on site.
- No time intervals yet: one window for the whole run.
- The study area is still the preliminary 1 × 1 km box. With ~1.5 s per scenario, a bigger area is affordable if the detours need it.
