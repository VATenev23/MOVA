# AGENTS.md

Instructions for every AI coding agent on this repo (Codex reads this file; Claude Code reads it through `CLAUDE.md`). Keep it short — details belong in `PROJECT_BRIEF.md` and `docs/`.

## Project

**MOVA** (move + vision; earlier working name „Изпробвай града“ / Try the City, still used in `docs/concepts/` and the repo name) — a web app that simulates a street closure in a real neighbourhood (Burgas, Meden Rudnik) with SUMO, compares traffic before/after (A/B/C), and searches a small catalog of allowed interventions for better trade-offs. Independent simulations run on separate workers — this is the "Distributed applications" entry for the John Atanasov IT tournament (registration by 29.11.2026, tournament 4–6.12.2026).

- Full spec: `PROJECT_BRIEF.md` (Bulgarian, long). Don't re-read all of it every session — read the sections relevant to the task. Map: §4–5 scope, §7–9 simulation/metrics/search, §11–13 architecture/DB/API, §16–17 stages, §25 done-checklist.
- Who does what and when: `docs/PLAN.md` (weekly gates, cut list, field work). Check the current week before picking up work.
- `docs/concepts/` is decision history, not a spec.
- Status: Stage 0 done (toy network, A vs B, in `packages/simulation`). Next: import the Meden Rudnik network (#9, see `data/regions/meden-rudnik/`) and write results in the shape of `packages/contracts/comparison.schema.json`.

Stack: Python + FastAPI + Pydantic, PostgreSQL + SQLAlchemy + Alembic, SUMO (`netconvert`, `duarouter`), React + TypeScript + Vite, MapLibre GL JS, Docker Compose, pytest, Playwright.

## Team workflow (2 people, several agents)

Two students work in parallel: **Valeri** (GitHub `VATenev23`, Claude Code + Codex) and **Iveta** (GitHub `IHNoneva24`, Claude Code). To avoid agents overwriting each other:

- **Never commit directly to `main`.** One branch per task: `feat/…`, `fix/…`, `docs/…`, `chore/…`. Merge through a pull request that the *other* person reviews.
- Before starting: `git pull` on `main`, then branch. Keep branches short-lived and small.
- Stay inside the area of your task. Don't reformat or "clean up" files you weren't asked to touch.
- Area ownership (§18 of the brief):
  - **Valeri — simulation & data:** `packages/simulation/`, `packages/analysis/`, `apps/worker/`, `data/`
  - **Iveta — product & UI:** `apps/web/`
  - **Shared — change only with agreement, call it out in the PR:** `apps/api/`, `packages/contracts/`, DB migrations, `compose.yaml`, this file
- If an API contract or DB schema change is needed, say so explicitly instead of quietly changing both sides.

## Commits and PRs

- Small commits, imperative English subject (`Add tripinfo parser`), body says *why* when not obvious.
- Never commit secrets, `.env`, large simulation outputs or caches (see `.gitignore`). Raw external data is fetched by a documented script, with source and license noted.
- Tests must pass before a PR is opened. Say in the PR how the change was verified.
- Both team members must be able to explain any merged code at the defence — prefer clear code over clever code.

## Conventions

- Code identifiers, commits and comments in English. UI text and user documentation in Bulgarian.
- Units: SI (seconds, metres). DB timestamps UTC; model time = seconds from scenario start. UUID ids.
- SUMO metric coordinates are not lat/lon — convert with the network projection before producing GeoJSON.
- Pin versions (Python, Node, SUMO, libraries) once the first integration test passes.
- Important technical decisions get a short note in `docs/decisions/`.

## Data honesty rules (non-negotiable — part of the product, see §6–8)

- Never silently drop, repair or skip trips. Every expected trip ends as arrived / still running / not departed / unroutable, and the counts must add up.
- A/B/C use the identical trip demand. A candidate with incomplete trips, unexplained teleports or routing errors is never auto-recommended.
- Label every result with its data level: synthetic/fixture, working model, or validated against observations. Never present synthetic traffic as measured.
- No hand edits to generated `.net.xml` — network changes go through plain XML + `netconvert`, as reproducible files/scripts.
- Explanations and reports use only numbers from actual results. No invented accuracy percentages, no LLM-generated causal claims.
- `null` ≠ 0: a missing P90 (no arrivals) is not a zero time.

## Boundaries

- Don't contact the municipality, schools or anyone else, and don't buy services — prepare materials and let the team act.
- Don't claim something works until it has actually been run. Report failures as they are.

## Commands

Windows PowerShell, from the repo root. Needs Python 3.12+. SUMO 1.28 comes from the `eclipse-sumo` wheel (found automatically) or the Windows installer with `SUMO_HOME` set.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e "packages/simulation[dev]" eclipse-sumo==1.28.0
$env:REQUIRE_SUMO = "1"                       # fail, don't skip, the real-SUMO tests if SUMO is missing
.venv\Scripts\python -m pytest
.venv\Scripts\python -m simulation.stage0     # A vs B on the toy fixture -> runs/stage0/<timestamp>/
```

Add more commands here only after they have worked on a clean machine.

SUMO on Windows can't open absolute paths with non-Latin characters (team folders are Cyrillic). Run SUMO tools with `cwd=` the run folder and bare file names, as `pipeline.run_scenario` does. Never pass absolute paths to SUMO.
