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
| D1 | Exact area and street to close in Meden Rudnik (must have at least 2 detours) | Both, after looking at the map together | Wed Nov 4 |
| D2 | Intervention catalog: the 6–8 changes "Find variants" may use (draft below) | Both | Thu Nov 5 |
| D3 | When and where to record traffic (draft below) | Both | Thu Nov 5 |
| D4 | Who the supervising teacher (ръководител) is. Needed for the declaration and docs | Both | Fri Nov 6 |
| D5 | Hosting: which Linux server, and who pays. Check the GitHub Student Developer Pack for free cloud credits first | Both | Wed Nov 18 |

## The minimum version (if everything goes wrong, this still wins points)

One area, one closed street, 4 interventions, one morning period, three traffic levels. Browser → API → database → **two workers** → A/B/C comparison on a map. Kill-a-worker recovery works. Online with test accounts. Results honestly labelled with their data level.

Everything else in the brief is extra. Build this version first, end to end, then improve it.

## Week by week

### Week 1 — Nov 2–8: tools, area, first simulation

**Valeri (simulation & data)**
- Install Python 3.12, SUMO (latest Windows release, set `SUMO_HOME`), and Node LTS.
- Stage 0 (brief §16): a tiny hand-made network with 2 routes. Run baseline and closure with the same trips. Parse `tripinfo` into arrived / not departed / unroutable, with counts that add up. Make it repeatable with one command.
- Export the chosen area from OpenStreetMap and import it with `netconvert`. Check the network: lanes, turns, traffic lights. Run baseline and closure with synthetic traffic, and **measure how long one run takes**.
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

**Valeri**
- `packages/simulation`: apply interventions through plain XML + `netconvert`, plus traffic-light timing through additional files.
- `apps/worker`: claim a job, run SUMO, upload results, report success or failure.
- Job-queue endpoints in the API (`/internal/...`, brief §12–13): `FOR UPDATE SKIP LOCKED`, leases, heartbeat.
- First traffic demand from the counts using SUMO's `routeSampler.py`.

**Iveta**
- `apps/api`: FastAPI, PostgreSQL + Alembic, login (HttpOnly cookie), regions, scenarios, experiments, and the comparison endpoint.
- `compose.yaml` for the API and database.
- Frontend: log in → pick an intervention → run → poll the status → show the real comparison.

**Together**
- **Traffic counts on 2 weekday mornings** (see "Field work").
- Daily: merge small PRs to `main` so integration never gets big and scary.

**Gate 2 (Sun Nov 15):** in a browser, create a scenario, press run, and the worker runs real SUMO. The comparison appears from the database — no fixtures.

### Week 3 — Nov 16–22: distributed system + Find variants

**Valeri**
- Recovery: an expired lease goes back to the queue, a late result from an old attempt is rejected, at most 3 attempts.
- **Second worker on Iveta's laptop**, connecting over the network with a worker token.
- Candidate generator from the catalog, keeping the closure mandatory. Run each candidate at traffic levels 0.8 / 1.0 / 1.2. Quality checks, non-dominated choice, rerun the finalists with more seeds.
- Calibrate with count day 1; check against count day 2 (brief §8.3).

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

## Field work: traffic counts (D3)

- **Where:** 3–4 points: the main entries into the area and the key intersection next to the closed street, counting turning movements there.
- **When:** two normal weekday mornings, e.g. 7:30–8:30. One is used for calibration, the other for checking. If school makes this impossible, record from a window or on a phone tripod, ask family to help, or record a shorter window and say so honestly.
- **How:** record phone video, then count later in 10-minute bins in a shared spreadsheet (columns: point, direction/turn, interval, cars, notes). Write down the date, weather and anything unusual.
- **Traffic lights:** stopwatch the cycle and the green time for each direction over about 5 cycles at each signal in the area.
- **Privacy:** only totals. No plates, no faces in what you keep.

## Draft intervention catalog (D2)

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
| 1 | — | |
| 2 | — | |
| 3 | — | |
| 4 | — | |
