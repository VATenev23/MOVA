# Handoff: state at the end of Wed 2 Dec 2026

**For:** a fresh session on Thu 3 Dec (Valeri's or Iveta's Claude). **Tournament:** Fri 4 Dec. Read this first, then `docs/plans/to-do.md` (task list) and `docs/competition/demo.md` (the timed show).

## 1. Where everything is

**`main`:** everything up to #127, buses included. It's deployed at https://mova-app.tech; nothing has been deployed since 1 Dec.

**Three open PRs.** All CI checks pass, they don't touch the same files, so the merge order doesn't matter, and **Iveta must review them** (AGENTS.md):

| PR | Branch | What | Files |
|---|---|---|---|
| [#128](https://github.com/VATenev23/MOVA/pull/128) | `docs/timed-defence` | **The timed show:** 10:00 of talk plus 5:00 of questions, to the second, with checkpoints at 3:15, 5:40 and 6:05 and fallbacks. Also the to-do list and this handoff. | `docs/competition/demo.md`, `docs/plans/to-do.md`, `docs/plans/handoff.md` |
| [#129](https://github.com/VATenev23/MOVA/pull/129) | `docs/documentation-appendix1` | **The documentation,** rewritten in the regulation's Appendix 1 structure (1 Тема … 4.7 Заключение). It prints on exactly 5 A4 pages in TNR 12 / 1.5 spacing, down from 7. Also `print_documentation.py` to check the page count. | `docs/competition/documentation.md`, `docs/competition/print_documentation.py` |
| [#130](https://github.com/VATenev23/MOVA/pull/130) | `feat/pitch-remote` | **The slides:** they can be changed from a phone or watch. Also the supervisor is off the team slide, and there's a new slide 9 for the buses, so the deck has 15 slides. Also the watch app (not installed; see §4). | `docs/pitch/*`, `apps/watch-remote/*` |

**Nothing is left unpushed on Valeri's Mac.** The local-only files are listed in §5.

## 2. Measured and decided today (2 Dec)

- **The time budget:** 15:00 per defence, including questions, and every student must take part. "Keeping to time" is scored under „Представяне и защита“ (20 of 100 points).
  - **Source:** the 2023 НЕТИТ regulation on mon.bg, plus the brief §22–23.
  - **Not checked yet:** the 2026 PDF, which is on Valeri's Windows laptop (to-do task 4).
- **The live site is ready for the demo.** On 1 Dec at 14:29, `demo-prep --with-buses` ran a search of 33/33 runs and C4 with buses (3/3). It took **2:07.5** in total, all on the server's one worker.
  - One A/B/C comparison takes 8–10 s on the server.
  - The search time with the two laptop workers is still to be measured at rehearsal 1.
- **The documentation format:** Appendix 1 asks for ЕГН, address and phone for each author, and these go **on the printed copy only, never in Git**. Whether „5 листа“ means 5 pages or 5 double-sided sheets isn't settled; ask the supervisor.
- **Supervisor:** off the pitch's team slide (Valeri's decision on 2 Dec). She stays in the documentation (the regulation requires a „Ръководител“ section) and in the leaflet.
- **Buses in the slides:** slide 9 uses only numbers already in `demo.md` and documentation §3:
  - +60 / +47 s against B, and the 240 m detour (seed 42);
  - slower in 5 of 5 seeds (42–46), with C4 failing quality in 3 of them.
  - In the live show, slides 5–9 and 13 are skipped (the site shows the same things); they are the fallback if the site fails.

## 3. The slide remote (how it works, how to run it)

**How it works:**
- The slides listen to `https://ntfy.sh/<topic>`, a free, open-source push service. They obey `next`, `prev`, `home` and `end`, and ignore everything else.
- Presses older than 15 s are dropped.
- **Delay:** 0.7 s measured from the Mac. Presses from the phone and the watch arrived too.

**Valeri's setup (done on 2 Dec):**
- **Two Shortcuts,** **Напред** and **Назад**, on the Mac. They sync through iCloud to the iPhone and the watch.
- **On the iPhone, put Напред on the Action Button** (Settings → Action Button → Shortcut).
- **The topic is private.** It's in those Shortcuts and in `apps/watch-remote/Remote.xcconfig` (gitignored), never in Git.
- **To make a new topic:** see `docs/pitch/REMOTE.md` §1, then rebuild the Shortcuts.

**Running the slides:**
- **The remote needs the slides served over http**, not opened as a file. That's what worked reliably on 2 Dec. From the repo root:
  ```bash
  python3 -m http.server 5180 --directory docs/pitch
  ```
  Then open `http://localhost:5180/?remote=<topic>` in Chrome, Edge or Brave and press F for full screen.
- **The dot next to the slide counter** is green when the remote is connected.
- **Until #130 is merged,** run that from a checkout of `feat/pitch-remote`.
- **The presenting laptop needs internet** (Wi-Fi or a phone hotspot). Without it, use the keyboard or clicks.

**The watch app** (`apps/watch-remote`) is built and compiles for the watch simulator, but it was **never installed on the watch**:
- Xcode 27.2 never listed Valeri's Apple Watch (Series 9, watchOS 27.2.1, paired, on the same Wi-Fi). Without that, Developer Mode never appears on the watch.
- **We tried:** restarting all three devices, the same Wi-Fi, iPhone Developer Mode (on) and Bluetooth (on).
- **Not tried:**
  - turning Bluetooth off on the iPhone so the watch uses Wi-Fi;
  - turning off VPN, Private Relay and Private Wi-Fi Address;
  - clearing the trusted computers.
- **Decision: the Shortcuts are used for Friday.** The app is for after the tournament.

**Mac-specific:**
- **python.org Python 3.14 has no certificates set up,** so scripts that call https fail. Run this first in each terminal:
  ```bash
  export SSL_CERT_FILE=$(python3 -m certifi)
  ```
  Or fix it for good by running `/Applications/Python 3.14/Install Certificates.command`.
- **zsh doesn't accept `VAR=… time cmd`.** Use `export` first.

## 4. What's left (owners and the "done when" are in `to-do.md`)

**Thu 3 Dec:**
1. **Iveta reviews and merges #128, #129 and #130.** Nothing needs deploying for them: they're docs, slides and a separate watch app.
2. **Rehearsal 1 with a stopwatch,** on the live site with both laptop workers. It is also the two-laptop test (#24) and the worker-stop test at 4:30.
   - Measure the search time and fill in the rehearsal table in `demo.md`.
   - Change the text where a segment overruns.
3. **GTFS cut-off at 12:00.** If БургасБус's file arrived, follow `last-days.md` steps 1–8. If not, keep the timetable data.
4. **Documentation:**
   - Check the 2026 regulation (pages or sheets, the folder contents).
   - Fill in the class, the supervisor's title and contacts, and the personal data **on paper**.
   - Print with `print_documentation.py`. Close #37.
5. **Backup video (#41):** a screen recording that follows the timed show, buses included. Keep it on both laptops and a flash drive.
6. **Rehearsals 2 and 3.** Each of you answers questions on the other's part. Close #40.
7. **Bus decision at 18:00:** keep „С автобуси“ in the 2:30 step, or untick it. Write it in `demo.md`.
8. **The folder:**
   - a labelled flash drive;
   - the documentation and the leaflet in separate pockets;
   - the copyright declarations (Appendix 4).
   - Check that the consent declarations reached the director. Close #36.
9. **Jury access:** test accounts for each role are in the registration, and the source code link works.

**Fri morning:** the "before leaving" list in `last-days.md`, plus `demo-prep` once more, and a test of the remote in the room before the jury comes in.

## 5. On Valeri's Mac only (not in Git, on purpose)

- **`apps/watch-remote/Remote.xcconfig`:** the topic, the bundle id and the personal team.
- **`apps/watch-remote/MovaRemote.xcodeproj`:** generated with `xcodegen`.
- **`.claude/launch.json`:** has a `pitch` entry for the local slide server on port 5180.
- **The share link with C4 and buses:** Valeri and Iveta have it, not Git.
- **The server's SSH key:** `~/.ssh/mova_server`. Iveta's own key is still to be added; see `last-days.md`, "Access".

## 6. Suggested sessions for tomorrow

Each one can start fresh from this file. They don't touch the same files, so they can run in parallel:

| Session | Brief | Files | Done when |
|---|---|---|---|
| **Rehearsal fixes** | After rehearsal 1, adjust the timed show: cut or reword the segments that overran, update the checkpoints, and record the search time. | `docs/competition/demo.md` | The table rows match what was said, and the talk ends by 10:00 |
| **Documentation print** | Apply the 2026 regulation's format rules if they differ. Make the print HTML and check it's ≤ 5 pages. Leave personal data blank for handwriting. | `docs/competition/documentation.md` | A 5-page PDF on the Desktop; #37 closed |
| **GTFS (only if the file arrived by 12:00)** | Convert, check against the official stop lists, test, deploy, then update the bus numbers in §3, `demo.md` and slide 9. | `data/regions/meden-rudnik/`, docs | The panel says „GTFS на „Бургасбус“ …“ and the numbers match |
| **Backup video** | Record the timed show on the live site, buses included. | none in Git | The video plays offline on both laptops |

**Rules every session keeps (AGENTS.md):**
- No new features: fixes, documents and rehearsal only.
- Numbers only from real runs.
- null ≠ 0.
- Never type passwords into the live site; the person types them.
- Never commit the topic, `.env` or personal data.
- One small PR per task, which the other person reviews.
