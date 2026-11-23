# Work plan — Nov 2 to Dec 6, 2026

How Valeri and Iveta get from "nothing installed" to a working, defended project. `PROJECT_BRIEF.md` says **what** to build; this file says **who does what, when, and what counts as done**. Update it when reality changes — a plan that's out of date is worse than none.

## Fixed dates

| Date | What |
|---|---|
| Mon Nov 2 | Start (only git installed so far) |
| **Fri Nov 27** | Our target: registration done, everything online |
| **Sun Nov 29** | Official registration deadline |
| Nov 30 – Dec 3 | Feature freeze: fixes, rehearsal, backups only |
| **Fri Dec 4 – Sun Dec 6** | Tournament, 15-minute defence including questions |

That's about 3.5 working weeks. Each week ends with a **gate**: a concrete thing that must work on `main`. If a gate slips, use the cut list below — don't start the next week's features on top of a broken base.

## Decisions to make this week (blocking)

| # | Decision | Who | By |
|---|---|---|---|
| D1 | ✅ **Decided Nov 2:** close Петрова нива between Константин Петканов and Георги Попаянов. See `data/regions/meden-rudnik/` | Both | Wed Nov 4 |
| D2 | ✅ **Agreed Nov 4:** 4 core interventions (C1–C4) and 2 extras (E5, E6) around Петрова нива. See `docs/decisions/0002-intervention-catalog.md` (PR #50) | Both | Thu Nov 5 |
| D3 | When and where to film the first count (see "Traffic data"). No longer blocking | Both | Week 2 |
| D4 | ✅ **Decided Nov 4:** the supervising teacher (ръководител) is **Росица Бъндева** | Both | Fri Nov 6 |
| D5 | Hosting: which Linux server, and who pays. Check the GitHub Student Developer Pack for free cloud credits first | Both | Wed Nov 18 |

## The minimum version (if everything goes wrong, this still wins points)

One area, one closed street, 4 interventions, one morning period, three traffic levels. Browser → API → database → **two workers** → A/B/C comparison on a map. Kill-a-worker recovery works. Online with test accounts. Results honestly labelled with their data level.

Everything else in the brief is extra. Build this version first, end to end, then improve it.

## Week by week

### Week 1 — Nov 2–8: tools, area, first simulation

**Valeri (simulation & data)**
- Install Python 3.12, SUMO (latest Windows release, set `SUMO_HOME`), and Node LTS.
- Stage 0 (brief §16): a tiny hand-made network with 2 routes. Run baseline and closure with the same trips. Parse `tripinfo` into arrived / not departed / unroutable, with counts that add up. Make it repeatable with one command.
- Export the chosen area from OpenStreetMap and import it with `netconvert`. Check the network: lanes, turns, traffic lights. Run baseline and closure with the **assumed demand** (homes → centre, see "Traffic data"), and **measure how long one run takes**.
- Write the first real **comparison JSON** (A vs B) and commit it as a labelled fixture for Iveta.

**Iveta (product & UI)**
- Install Node LTS and Python 3.12. Docker Desktop is needed from week 2 and requires WSL2.
- `apps/web`: Vite + React + TypeScript + MapLibre, showing the area's streets from a GeoJSON file.
- Comparison screen against the fixture JSON: headline numbers (completed trips, mean, P90), streets coloured by change with a legend, and a "data level" badge.
- Read brief §10 (screens) and §13 (API). Draft the API contract with Valeri.

**Together**
- D1–D4.
- Agree on the **comparison JSON shape** and put it in `packages/contracts/` (Wed). This is what lets you work in parallel without waiting for each other.

**Gate 1 (Sun Nov 8):** the real Meden Rudnik network runs baseline + closure in SUMO with complete trip accounting. The web app shows that result on a map, read from a file.

### Week 2 — Nov 9–15: the whole path, end to end

**Order (agreed Nov 4):** Iveta starts first with the API skeleton (#18: FastAPI + PostgreSQL + Alembic + compose), because the worker and the job-queue endpoints plug into it. Valeri starts once #18 is merged: the catalog file and interventions (#14), then the job queue (#16) and the worker (#15).

**Valeri**
- `packages/simulation`: apply interventions through plain XML + `netconvert`, plus traffic-light timing through additional files.
- `apps/worker`: claim a job, run SUMO, upload results, report success or failure.
- Job-queue endpoints in the API (`/internal/...`, brief §12–13): `FOR UPDATE SKIP LOCKED`, leases, heartbeat.
- Turn the homes → centre estimate into a SUMO trip file (demand v1, labelled "assumed"). When counts exist, adjust it to match them with SUMO's `routeSampler.py`.

**Iveta**
- `apps/api`: FastAPI, PostgreSQL + Alembic, login (HttpOnly cookie), regions, scenarios, experiments, and the comparison endpoint.
- `compose.yaml` for the API and database.
- Frontend: log in → pick an intervention → run → poll the status → show the real comparison.

**Together**
- If possible: **film the Петрова нива / Георги Попаянов junction** for 30–60 min one weekday morning (see "Traffic data"). Nothing waits on it.
- Daily: merge small PRs to `main` so integration never gets big and scary.

**Gate 2 (Sun Nov 15):** in a browser, create a scenario, press run, and the worker runs real SUMO. The comparison appears from the database — no fixtures.

### Week 3 — Nov 16–22: distributed system + Find variants

**Valeri**
- Recovery: an expired lease goes back to the queue, a late result from an old attempt is rejected, at most 3 attempts.
- **Second worker on Iveta's laptop**, connecting over the network with a worker token.
- Candidate generator from the catalog, keeping the closure mandatory. Run each candidate at traffic levels 0.8 / 1.0 / 1.2. Quality checks, non-dominated choice, rerun the finalists with more seeds.
- If counts exist: compare the assumed demand with them, adjust, and record the error (brief §8.3). A second count, if there is one, is used only for checking.

**Iveta**
- "Find variants" form showing the number of runs; progress as completed/total.
- Finalist cards with an honest trade-off text built from real numbers. Map of differences.
- Read-only share link. "Data and assumptions" panel.
- Playwright for the main flow (log in → change → run → compare → share).

**Gate 3 (Sun Nov 22):** kill a worker mid-job and the job finishes on the other one, accepted exactly once. "Find variants" returns real finalists, and the closure is never dropped.

### Week 4 — Nov 23–29: online, measured, documented

**Valeri**
- The three measurement experiments (brief §20): solution quality, 1 vs 2 workers speed-up, and the failure test. Save the raw numbers.
- Validation report: where the counts were taken, the error, and the limitations.

**Iveta**
- Deploy to the server (D5). HTTPS, test accounts for each role, backup.
- Check everything from a different computer and network.
- Leaflet design (брошура).

**Together**
- Competition documentation, **max 5 A4 pages** (brief §23): Valeri writes the model/algorithm part, Iveta the product/architecture part.
- README with real commands that worked on a clean machine.
- **Register by Fri Nov 27.**

**Gate 4 (Fri Nov 27):** a stranger can open the URL, log in with a test account, and run a comparison. Registration is submitted.

### Nov 30 – Dec 3: freeze and rehearse
- Only fixes for real bugs. No new features.
- Rehearse the 9–10 minute demo (brief §22) at least 3 times, with each person able to answer questions about the *other* person's part.
- A backup video of the real system working, plus locally runnable demo data.
- Prepare answers: where the traffic comes from, why to trust the numbers, what SUMO does vs what we wrote, what happens when a worker dies.

## Traffic data: estimate first, count later (D3)

Nothing in the build waits on filming. Results are labelled honestly at each step:

1. **Assumed demand (now):** every residential building in OSM sends morning trips toward the Burgas centre, sized by its estimated homes. Method and assumptions are in `data/regions/meden-rudnik/README.md`. Data level: *working model*.
2. **First count (week 2–3, if possible):** film the **Петрова нива / Георги Попаянов** junction, the busiest assumption, for 30–60 min on a normal weekday morning (e.g. 7:30–8:30). One phone on a window or tripod is enough.
3. **More counts (optional):** a second morning or another entry point. Use it for checking, not tuning, so we can report an honest error. Data level: *checked against counts*.

Counting the video: 10-minute bins in a shared spreadsheet (columns: point, direction/turn, interval, cars, notes). Write down the date, weather and anything unusual.

Counting here makes the **method** trustworthy (homes per building, trips per home), and it can be reused for other districts. A new district would still need a quick spot check before calling it accurate.
- **Traffic lights:** stopwatch the cycle and the green time for each direction over about 5 cycles at each signal in the area.
- **Privacy:** only totals. No plates, no faces in what you keep.

## Draft intervention catalog (D2)

**Proposal with exact streets and junctions:** [`docs/decisions/0002-intervention-catalog.md`](decisions/0002-intervention-catalog.md) (4 core items, 2 extras, built from the first Петрова нива run). The original generic draft:

Pick 6–8. The first four are the safest technically:

1. **Change traffic-light green split** (±10 s between directions). No network rebuild needed.
2. **Ban a turn** at a specific intersection.
3. **Lower the speed limit** on a residential street, to discourage cut-through traffic.
4. **Ban a turn + retime the light** together (a common real-world pairing).
5. **Make a two-way street one-way** (only for segments verified after `netconvert`).
6. **Reverse an existing one-way street** (only if verified — brief §5).
7. **Restrict a street to local access**, if it can be modelled honestly.

Constraint for every candidate: **every residential zone stays reachable.** Meden Rudnik is residential, so residents' access must not silently break (a gap in the brief).

## Cut list (cut in this order when behind)

1. All P1 items: trajectory animation, the bus/GTFS layer, wider direction editing.
2. Reversing one-way streets → keep only turn bans, light timing and speed limits.
3. Result cache and idempotency keys.
4. The "refine with more repetitions" button → run fixed repetitions automatically instead.
5. JSON/CSV export.
6. Separate admin role → a single role plus a seeded admin.
7. Validation against counts → keep the "working model" label honestly; never fake it.

**Never cut:** complete trip accounting, the same demand for A/B/C, two workers with recovery, being online with test accounts, tests for the comparison logic.

## How we work every day

- **15-minute sync** each evening: what got merged, what's blocking, what's next. A message works too.
- **One branch per task**, small PRs, and the other person reviews (see `AGENTS.md`). Review within a day so nobody waits.
- **Contracts first:** when a JSON shape or endpoint changes, update `packages/contracts/` in its own PR before building on it.
- **Sunday evening:** run the week's gate together on `main`. Write down what works in this file.
- **Track tasks as GitHub Issues**, one milestone per week, labels `area:sim`, `area:web`, `area:shared`.
- **Agents:** start each session by pointing the agent at the task and the relevant brief sections, not "build the project". One agent per branch.

## Progress log

| Week | Gate result | Notes |
|---|---|---|
| 1 | Code done, merging | Nov 2: tools installed, Stage 0 (PR #42), CI, D1 (PR #43). Nov 3: Meden Rudnik network A/B (PR #48), comparison contract (#47) and fixture (#49), web map and comparison screen (#44, #46). Nov 4: real result on the map (#51), D2 agreed (#50), D4 decided |
| 2 | ✅ Gate 2 passed (checked live Nov 6) | Browser → API → worker runs SUMO → comparison from the database, no fixtures: C2 from the site gave the same numbers as the command line. Login, experiments and the run flow (#59, #62, #63), job queue and worker (#57, #62), interventions C1–C4 (#62) |
| 3 | ✅ Gate 3 passed (measured Nov 19) | A worker killed with SIGKILL mid-job: the job finished on the other worker 45.75 s later, accepted once, same result (#64, #80). Find variants on the workers (#65, #72). Missing traffic light added (#66): no measure beats the closure alone. 2 workers 1.89×, 4 workers 3.42× |
| 4 | In progress | Done: measurements (#80), validation report (#83), documentation drafts and leaflet (#75, #81, #76), demo script (#86), server setup written (#74). Left: choose hosting (D5) and deploy, second worker on Iveta's laptop (#24), register by Nov 27 |
