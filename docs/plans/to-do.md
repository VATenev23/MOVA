# To-do until the defence (Fri 4 Dec 2026)

**Written:** Tue 1 Dec, after checking Iveta's PRs #122–#127. **Owner:** Iveta does the work, as decided on 1 Dec (`last-days.md`), and Valeri reviews. Tasks marked **Valeri** need his laptop or his presence.

The timed run-of-show is in `docs/competition/demo.md`, „Сценарий до секундата“.

## The time budget (from the regulation)

- **Defence:** at most **15:00 per project, including the questions**. Every student must take part.
- **Our split:** 10:00 of talk and live demo, then 5:00 of questions.
- **Scoring:** "Представяне и защита" is 20 of the 100 points. It explicitly includes keeping to time ("спазване на време"), evidence from testing, user documentation, the system description and the advertising materials.
- **Run-of-show:** 9:40 is planned, plus 20 s of reserve.
  - The pitch slides open and close the talk (1:20 at the start, about 2:20 at the end).
  - The live site fills the middle (5:40).
  - Slides 5–9 and 13 are skipped. The site shows the same things live (slide 9 is the bus result), so these slides are the fallback.
- **Pace:** at most about 1.5 words a second in any segment, which leaves time for the clicks.

**The source of these rules:** the 2023 НЕТИТ regulation (mon.bg) and the brief §22–23, which read the 2026 one. The 2026 PDF is on Valeri's Windows laptop (`26regl-ns_netit_29102026.pdf`), and mon.bg didn't serve it today. **Check the 2026 PDF once** for the minutes, the documentation format and the contents of the folder (task 4).

## Findings from the check

1. **Iveta's PRs are good.** #124–#127 match the bus results:
   - +60/+47 s and the 240 m detour, both from seed 42;
   - seeds 42–46 are honestly flagged as failing quality in 3 of 5 runs;
   - `demo-prep --with-buses` only changes the comparison and refuses a region without bus data.
2. **The old demo script didn't fit in time.**
   - It ran 10 minutes of live demo with no slides. The pitch's 14 slides came on top of that.
   - The 4:00 row alone held about 150 words for 60 s.
   - Now the slides and the live demo form one timed show.
3. **The live site has never run „Намери варианти“.** Its database has only 5 comparisons, the slowest 10 s. The demo shows a finished search at 6:05, so the search has to exist there before Friday (task 2).
4. **The documentation is 7 pages in the regulation's format,** not 5.
   - **The format:** Times New Roman 12 pt, 1.5 line spacing, A4, 2 cm margins.
   - **What the regulation asks for:** Appendix 1 sets the sections, and our §1–8 don't follow them:
     - ТЕМА;
     - АВТОРИ, with ЕГН, address, phone, email, school and class for each;
     - РЪКОВОДИТЕЛ;
     - РЕЗЮМЕ, split into 4.1 Цели … 4.7 Заключение;
     - illustrations from the UI.

## Tasks

| # | When | Who | Task | Done when |
|---|---|---|---|---|
| 1 | Tue | Valeri + Iveta | **Iveta's SSH key** on the server (`last-days.md`, "Access"). | `ssh -i ~/.ssh/mova_server ubuntu@130.61.118.196` works from her laptop. |
| 2 | ✅ Tue 14:29 | Valeri | **Done:** search 33/33 and C4 with buses succeeded on the server worker, 2:07.5 in total. **Prepare the live site:** `python deploy/demo-prep.py --api https://mova-app.tech --email <planner> --with-buses`. Write down how long the search took. | It prints `demo state ready`. The run list shows a finished search and a C4 run with buses. The search time goes into the „Сценарий“ intro in `demo.md`. |
| 3 | Tue–Wed | Iveta, Valeri reviews | **Documentation to 5 pages, in the Appendix 1 structure.** Map our §1–8 onto 4.1–4.7: 1 → 4.1, the stages and roles → 4.2, the honesty rules and the hard parts → 4.3, 5 and 6 → 4.4, 3, 4, 7 and 8 → 4.5, 2 → 4.6, plus a new 4.7. Cut sentences, not numbers. Add 2–3 screenshots. | Printed in TNR 12 / 1.5, it fits in 5 A4 pages. The authors' ЕГН, addresses and phones are on the **printed copy only, never in Git**. Closes #37. |
| 4 | Tue | Valeri | **Read the 2026 regulation** on the Windows laptop. Check: 15 min with questions? 5 "листа": pages, or double-sided sheets? The folder contents? | Anything that differs from this file is written here. |
| 5 | Wed | both | **Rehearsal 1, with a stopwatch,** on the live site with the laptop workers. Fill in the table in `demo.md`. | The talk ends by 10:00. The checkpoints at 3:15, 5:40 and 6:05 hold, or the plan is changed. |
| 6 | Wed | both | **Two-laptop test (#24):** it is the 4:30 part of the show, so rehearsal 1 is the test. | The job returns after the stop, the other worker finishes, and the result is accepted once. Close #24. |
| 7 | Wed | Iveta | **Backup video (#41):** a screen recording that follows the run-of-show, buses included, about 6 min. Keep it on both laptops and a flash drive. | It plays offline. |
| 8 | Thu 12:00 | Iveta | **GTFS cut-off.** If the file has arrived, follow `last-days.md` steps 1–8. If not, keep the timetable data. | The panel's source line and the numbers in §3 and `demo.md` agree with the live site. |
| 9 | Thu | both | **Rehearsals 2 and 3.** In each, the other person asks the questions from „Въпроси“, and each of you answers for the other's part. | All 3 rows filled in. Close #40. |
| 10 | Thu 18:00 | both | **Bus decision:** keep „С автобуси“ in the 2:30 step, or untick it. | Written in `demo.md`. If it's off, the 3:15 row drops the bus sentences. |
| 11 | Thu | both | **The folder (regulation):** a labelled flash drive with the final version, the documentation and the leaflet in separate pockets, and the copyright declaration (Appendix 4) for each of you. Check that the consent declarations (Appendix 2/3) went to the school director. | Everything is in the folder. Leaflet printed. Close #36. |
| 12 | Thu | Iveta | **Jury access:** test accounts for each role (admin, planner) are in the registration, and the source code link works. | The jury can log in at mova-app.tech as each role. |
| 13 | Fri morning | both | The "before leaving" list in `last-days.md`, plus `demo-prep` once more, so the newest runs are the demo's. | All boxes ticked. |

## Not doing

- **New features, and any change to the model or the search.** Fixes only.
- **A presenter clock in the slides.** The jury sees the screen. A phone stopwatch is enough.
