# Pilot item 5: CO-PO attainment, part 1. Acceptance checks

**Status: APPROVED 2026-12-01 with the defaults below** (go-ahead: "continue which is the best, dont ask me").
The faculty answers asked for in `docs/CO_PO_DATA_MODEL.md` (section 8) and `docs/OBE_REFERENCE.md` (section 6) are not in
yet, so every open point uses the common-practice default from `docs/obe_seed.json` and is a **setting per regulation**, never
code. When the pilot college's IQAC answers, change the setting; past results keep the rule version they were computed with.

## Decisions (defaults adopted)

| # | Open question | Default used | Where to change it |
|---|---|---|---|
| C1 | NBA, NAAC or both first? | **NBA UG Engineering, GAPC 4.0 (11 POs)**. The GAPC 3.0 set (12 POs) is also loaded for older batches. NAAC export later. | PO set per regulation |
| C2 | Tier I or II? | **Tier II** (affiliated): warn above 3 PSOs, never more than 4. | - |
| C3 | CO target mode | **Fixed threshold, 60% of the marks**. "More than the class average" is the other mode. | Attainment rule |
| C4 | Level bands, PO target | **Level 3 if at least 70% of students reach the target, 2 at 60%, 1 at 50%**; PO target **2.0**; 2 decimals. | Attainment rule |
| C5 | Absent students | **Left out** of that question's count (the other choice: counted as zero). | Attainment rule |
| C6 | Course CO levels to course PO value | **Correlation-weighted average** (other choice: simple average). Programme level = simple average over courses (prescribed). | Attainment rule |
| C7 | Internal only, or the university exam too? | **Internal assessments only** in part 1. University exam (SEE) import comes in part 2. | - |
| C8 | Question-wise marks? | **Yes**, per question. Total-only works by entering one question carrying the whole paper. | - |
| C9 | Who edits what | College admin (acting as HoD and IQAC until the HoD scope is built): POs/PSOs, COs, CO-PO map, rules, unlocking. Teacher: assessments, questions, tags and marks of **their own** offerings only, then locks them. Management: reads attainment. | - |
| C10 | Correlation "-" | Stored as no row (never 0), so it does not drag averages down (prescribed). | - |

## What part 1 is

1. **Outcomes.** Each regulation points at a PO set (read-only, from NBA). PSOs per programme (0-4). COs per subject (warn
   above 6), each with a Bloom level. The course articulation matrix: each CO against each PO/PSO, 1/2/3 or "-".
2. **Assessments.** A teacher adds an assessment (Internal 1, assignment, quiz, lab) to their own offering, its questions
   (label, marks, Bloom level) and each question's CO split in percent (one CO = 100; two COs e.g. 60/40; must add up to 100).
3. **Marks.** One grid per assessment, students by questions; "AB" for absent; nothing above the question's maximum. The
   teacher locks the assessment when done; after that only the college admin can change a mark, with a reason (audited).
4. **Attainment.** Worked out live from the marks and the current rule: per CO, the share of students reaching the target and
   the level; per offering, the course's PO/PSO values; per batch, direct PO/PSO attainment (average over courses) against
   the target. Excel export of both. "Save snapshot" stores the numbers with the rule version and an inputs hash as
   accreditation evidence.

## Acceptance checks

**Calculation**
1. Golden example: CO1 scores 80, 70, 55, 40, 65 with threshold 60 gives 3 of 5 students, 60%, level 2. CO levels 2, 3, 1
   mapped to PO1 with strengths 3, 2, 1 give 13/6 = 2.17.
2. Changing the threshold, the bands, the target mode or the course PO formula changes the results with no code change;
   each saved change is a new rule version and the old version is kept.
3. A question tagged 60/40 to two COs counts its marks 60/40 in each CO's score.
4. An absent student is left out (default) or counted as zero, exactly as the rule says. A student with no marks entered for
   a CO is not counted and the page says how many marks are missing.
5. "Class average" mode: a student attains when their CO score is above that CO's class average.
6. Programme level: direct PO attainment for a batch is the simple average of the course values of the courses that address
   that PO; courses that do not address it are left out.

**Rules and safety**
7. A CO cannot be mapped to a PO outside its regulation's PO set or another programme's PSO; a question cannot be tagged to
   another subject's CO; shares must add up to 100; marks above the maximum or below zero are refused.
8. A teacher cannot see or change another teacher's offering, assessments or marks (403); students and Accounts get 403;
   Management can read attainment pages but changes nothing (403 on every change).
9. After locking, the teacher cannot change marks or questions; the college admin can change a mark only with a reason; every
   change to outcomes, maps, rules, questions and marks is in the audit log.
10. College A's outcomes, maps, marks and results are never visible from College B.
11. Attainment for 60 students by 20 questions is worked out in under 1 second, with a fixed number of queries.
12. The Excel exports show the same numbers as the page.

## As built (2026-12-01, branch `feat/co-po-attainment`)

New tenant app `obe` (audited). Pages under `/obe/`: overview, rule per regulation (PO set and a new rule version on each
change, history kept), PSOs per programme, COs and the CO-PO matrix per subject, per offering the assessments, questions
with CO shares and Bloom level, a marks grid (AB = absent, empty = not marked yet), lock and unlock, CO attainment with the
course PO values, Excel export and "Save snapshot"; per batch the direct PO/PSO attainment against the target, with Excel.
The NBA PO sets (GAPC 4.0 and 3.0) are loaded into every college by a migration from `obe/reference.json` (a copy of the
prescribed part of `docs/obe_seed.json`, because `docs/` is not shipped in the image). The calculation is pure functions
in `obe/calc.py`. `seed_demo` adds five COs, a map and one locked internal test with marks for the demo college.

35 tests (`obe/tests/`: 9 for the calculation, 26 for pages and rules; checks 1-12) plus one seed test; Management's
read-only walk now allows the six CO-PO read pages. Eight rules were broken on purpose (teacher ownership, lock, reason,
shares, maximum mark, absent rule, map values, threshold boundary) and each was caught. Checked in a browser on the demo
college: overview, offering attainment, batch attainment, questions and marks pages, no console errors.

Before telling a college "accreditation-ready": have their IQAC confirm or change the defaults C1-C6, and get one past
course's calculation in Excel to check our numbers against theirs (`docs/OBE_REFERENCE.md`, question 10).

## Not in part 1
University exam (SEE) import and CIE:SEE weighting; rubric assessments; indirect attainment (surveys) and the overall
direct/indirect figure; Excel import of question-wise marks; performance indicator (PI) codes; course file with evidence
uploads; the NBA SAR table export in its exact layout; NAAC export; HoD-only-own-department editing; student view of CO levels.
