# Last days before the tournament: what's left

**For:** Iveta, who from 1 Dec also takes over Valeri's tasks (see the end) · **Written:** Tue 1 Dec 2026 · **Tournament:** Fri 4 Dec · **Bus cut-off:** Thu 3 Dec, 18:00

## Where we are

Everything is built, merged and online at **https://mova-app.tech**, buses included.

- **Bus PRs:** all 12 are merged (#109, #111–#121).
- **Deploy:** done on 1 Dec. The server's worker runs buses; Меден рудник has lines 9 and Б12 in both directions.
- **Checked on the live site:** a C4 run with buses went through the server's own worker. It can be seen without logging in through the share link Valeri sent you; the link isn't in Git, on purpose. Line 9 toward the centre is +60 s against B, Б12 +47 s. Both detour 240 m, all 18 buses arrive, and every stop is served.
- **Not done yet:**
  - the documents, the demo script, the pitch and the leaflet still describe MOVA without buses;
  - the real GTFS from БургасБус hasn't arrived;
  - none of the three rehearsals has happened.

From now on it's **fixes, documents and rehearsal only.** No new features.

---

## Iveta

Ordered by when. Each task says what "done" means. One small PR per task, which Valeri reviews.

### Today (Tue 1 Dec)

**1. Your own account on the live site** (5 min)
In your terminal (it asks for the password twice; nothing shows while you type):
```bash
ssh -t -i ~/.ssh/mova_server ubuntu@130.61.118.196 'cd ~/mova && sudo docker compose -f compose.yaml -f deploy/compose.prod.yaml --env-file deploy/.env exec api python -m mova_api.users add <your email> --role admin'
```
You need Valeri's SSH key for this; otherwise he runs it and you type the password on his laptop.
*Done when:* you can log in at mova-app.tech and see the planner's runs.

**2. Check the live site from another network** (closes #35, 20 min)
Use the checklist in `deploy/README.md` §7, on your phone over **mobile data**, plus the buses:
- [ ] the site opens with no certificate warning;
- [ ] log in → „Нов вариант“ → C4 + „С автобуси“ → „Пусни“ → A, B and C become „готово“;
- [ ] the map shows the dashed bus lines with the „9“ and „Б12“ labels, and the „Градски транспорт“ panel has numbers;
- [ ] the run list shows „· с автобуси“;
- [ ] a share link opens in a private window without logging in;
- [ ] the admin sees the planner's runs; the planner doesn't see the admin's;
- [ ] on the phone, no horizontal scrolling.

*Done when:* every box is ticked and #35 is closed. Anything that fails becomes an issue for Valeri, with a screenshot.

**3. Close what's finished:** #34 (deploy online) and #27 (D5 hosting) are done. Close them with a link to mova-app.tech.

### Wed 2 Dec

**4. Demo script with buses** (`docs/competition/demo.md`, ~1 h)
- **Where the buses go:** add the bus run to the 3:00–4:00 part. When the jury picks a measure in „Нов вариант“, tick „С автобуси“ too. Then show the „Градски транспорт“ panel as part of the C result (Valeri's 4:00 line).
  - If the jury picks C4, the numbers are the ones above.
  - If they pick something else, read the panel: the honest version is whatever it shows.
- **Keep it to 10 minutes:** shorten something else by ~30 s, for example the 6:30 "simpler methods" table.
- **What to say about buses** (use only numbers from the screen):
  - „Автобусите са по разписанието на „Бургасбус“: линии 9 и Б12, 18 автобуса за сутрешния час.“
  - „Същите автобуси в A, B и C. Ако мярка накара автобус да пропусне спирка, тя никога не се препоръчва.“
  - Say the assumptions plainly: 20 s at a stop, 07:30 = start of the model, the timetable is a plan and not observed buses, passengers aren't modelled.
- **New questions to prepare** (in „Въпроси, които вероятно ще дойдат“):
  - Why only 9 and Б12? → They are the lines on these streets; 91 runs the same streets as 9 inside the area.
  - Where is the data from? → The burgasbus.info timetables and stop lists; GTFS from БургасБус if it has arrived.
  - Is it real time? → No: the timetable, not live positions.
  - Why do buses make cars a bit slower? → They take road space, so bus runs are compared only with bus runs.
- **Fallback** (in „Резерви“): if a run with buses fails on stage, open the prepared share link (the one Valeri sent).

*Done when:* the script has the bus part, fits in 10 minutes, and Valeri has read it.

**5. Documentation** (`docs/competition/documentation.md`, ~1.5 h; **limit: 5 A4 pages**)
Your sections:
- **§2 Продукт:** the „С автобуси“ switch, the „Градски транспорт“ panel, the bus lines on the map, missed-stop warnings.
- **§5 Архитектура:** buses travel as one more input file (`transit.json`) only when the switch is on, so runs without buses are byte-identical to before. The worker runs them with the cars. One line is enough.
- **§7 Как проверяваме:** the bus tests. There are 151 simulation, 122 API and 21 worker tests now, plus your e2e test with buses. Also the off-switch check: outputs byte-identical to `main` apart from SUMO's timestamp.
- **§8 Технологии и лицензи:** the bus data source „Източник: „Бургасбус“ ЕООД / Община Бургас“ (their terms require it) and the stop positions from OpenStreetMap (ODbL).

Valeri writes the bus part of §3 (the model and its assumptions). Watch the page count: if it goes over, cut words, not facts.
*Done when:* the PDF print is at most 5 pages and Valeri has reviewed it.

**6. Pitch and leaflet: buses are no longer "next"**
- `docs/pitch/index.html` (the „Следва“ list, about line 279) and `docs/competition/leaflet.html` (the „Следва“ box, about line 195):
  - Remove „Автобусните линии (9, 91, 92, Б12) и спирките им.“ That is done now.
  - Put in its place, for example, „Автобусите по живите данни на „Бургасбус“ (GTFS, реално време).“ Or another honest next step you agree with Valeri.
- If there's room in the pitch, add one slide or block: the C4 bus result (+60 s / +47 s, 240 m detour), labelled „едно пускане, по разписание“.
- Re-render `leaflet.pdf`.
- **Only if the leaflet isn't printed yet.** If it is, leave the leaflet alone and just say it in the pitch.

*Done when:* nothing says buses are a future step.

**7. Screenshots** for the documentation and the pitch: the map with the bus lines, the „Градски транспорт“ panel, and a missed-stop warning. The made-up example file shows one; label any screenshot of it „пример“.

### Thu 3 Dec

**8. When the GTFS file arrives** (Valeri converts and deploys it; you check):
- The panel's source line changes from „burgasbus.info …“ to „GTFS на „Бургасбус“ …“.
- The numbers change a little, because the times are now real. Update the demo script's numbers if they moved.

**9. Two-laptop worker test** (#24, with Valeri, 20 min)
Both laptops run a worker against mova-app.tech. Start „Намери варианти“, then stop one worker in the middle. *Done when:* the other worker finishes the search, the result is accepted exactly once, and #24 is closed.

**10. Backup video** (#41): a screen recording of the full demo on the live site, **including a run with buses**. Keep a copy on both laptops, not only in the cloud.

**11. Three rehearsals** (#40). Fill in the table at the end of `demo.md`. In each one, **each of you answers questions about the other's part**; that's what the brief asks.

**12. Decision at 18:00, together:** buses on in the demo (if the live checks pass and the rehearsal went well) or mentioned as the next step. Write the decision in `demo.md`.

**13. Declaration (Приложение 4):** fill in your form the way Valeri did:
- name, class, school, project MOVA;
- the tools;
- the resources boxes:
  - лично мои;
  - с разрешение: data of „Бургасбус“;
  - свободно разпространяващи се: OpenStreetMap, OpenFreeMap, open-source libraries.
- Check the AI-tools question with your supervisor before ticking „Програмният код е мое дело“.

### Fri 4 Dec, before leaving

- [ ] Both laptops charged, chargers packed, a phone hotspot ready.
- [ ] The backup video on both laptops.
- [ ] mova-app.tech answers, and the shared link opens.
- [ ] The local fallback works: `docker compose up`, plus `python deploy/demo-prep.py` on both laptops (`docs/competition/demo.md`, „Резерви“).
- [ ] Printed: the documentation, the declarations, the leaflets.

---

## Valeri's tasks: Iveta takes them over (decided 1 Dec)

From 1 Dec Iveta carries on with **both** lists from her own Claude Code. Valeri still reviews her PRs, because AGENTS.md says the other person reviews every PR. He also stays reachable for the steps below that need his laptop once.

**Done already:** the bus paragraph of documentation §3 is in #123. Review and merge it together with your sections.

### First: access you need (once, ~10 min, with Valeri)

| What | Why | How |
|---|---|---|
| **SSH to the server** | `deploy/push.sh`, accounts, logs | Make your own key: `ssh-keygen -t ed25519 -f ~/.ssh/mova_server`. Send Valeri **only the `.pub` file**. He adds it to the server with `ssh -i ~/.ssh/mova_server ubuntu@130.61.118.196 'cat >> ~/.ssh/authorized_keys' < iveta_mova_server.pub`. Never send or receive a private key. |
| **Your account on mova-app.tech** | runs and demo-prep | Task 1 above, once SSH works. |
| **The Меден рудник network** (`data/regions/meden-rudnik/generated/`, not in Git) | the bus tests on Меден рудник, `push.sh` | Build it once: `python -m simulation.region data/regions/meden-rudnik` (README, "Стартиране локално"). It downloads the pinned 5 Nov OSM snapshot, so it's identical to Valeri's. |

### Then Valeri's list

| When | What | How (for your Claude) |
|---|---|---|
| Tue–Wed | **demo-prep on the live site** | `python deploy/demo-prep.py --api https://mova-app.tech --email <your account>`. You type the password at the prompt. It prints `OK` only if the search and the C4 comparison both succeed. |
| Optional, Wed | **C4 with buses at more seeds,** so the demo can say "in N of M runs" | Run C4 with buses at seeds 42–46 with `run_scenario` and `NetworkSource(..., transit=…)` (see `tests/integration/test_transit_sumo.py`). Report only what the runs show. If it isn't done, the demo says "one run". |
| **When the GTFS arrives** | convert, check, deploy | 1. Put the file in `data/regions/meden-rudnik/raw/` (gitignored). 2. `python -m simulation.transit_gtfs data/regions/meden-rudnik/raw/<file>.zip data/regions/meden-rudnik --date 2026-12-04`. 3. Read the stderr report and `source.conversion_notes`. Compare the stops and a few times with the official stop lists (data README, "Bus lines"). 4. Run the tests with `REQUIRE_SUMO=1`. 5. Open a PR; Valeri reviews. 6. `bash deploy/push.sh ubuntu@130.61.118.196 ~/.ssh/mova_server mova-app.tech`. 7. Check the panel's source line says „GTFS на „Бургасбус“ …“. 8. Update the „90 сек на спирка“ clause and the numbers in documentation §3 and the demo script. If the file isn't in by **Thu 12:00**, keep the timetable data. |
| Any time | **#38 (README with tested commands)** | #98 followed the README on a clean machine and fixed what it found. Close #38 if nothing in the README changed since, else follow it once more. |

**Rules your Claude must keep (AGENTS.md, decision 0005):**
- Buses stay a switch that is off by default.
- Never silently drop or repair a trip, a bus or a stop.
- null ≠ 0.
- Numbers only from real runs.
- Don't type passwords into the live site; you type them.
- Don't contact БургасБус or anyone else on the team's behalf.

## If something goes wrong

| Problem | What we do |
|---|---|
| A bus run fails on the live site | Show the prepared share link; tell Valeri what you saw. |
| mova-app.tech is down on Friday | The local fallback on a laptop (`demo.md`, „Резерви“), then the backup video. |
| The GTFS file is late or messy | Keep the timetable version: it's real, official data, labelled as such. |
| Documentation over 5 pages | Cut sentences, not numbers; the details live in the README and `docs/`. |
