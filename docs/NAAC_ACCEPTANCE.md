# NAAC data pack: acceptance checks

Status: APPROVED with defaults (2026-12-11). Roadmap Tier B item 9. Branch `feat/naac-exports`, stacked on
`feat/whatsapp-marks-alerts`.

## Why

Every affiliated college files an AQAR (Annual Quality Assurance Report) with NAAC each year, and the IQAC spends weeks
counting students, teachers, programmes, scholarships and CO-PO attainment by hand from registers. Most of those numbers
are already in the ERP. The data pack fills them for one academic year, shows where each figure came from, and leaves a
clear blank for what the ERP does not hold.

## What NAAC asks (checked 2026-12-11)

- The metric numbers follow the **Revised Accreditation Framework AQAR for affiliated / constituent UG colleges**, as
  used in colleges' published AQARs (for example 2.1.1 enrolment, 2.2.2 student : full-time teacher ratio, 2.4.1 teachers
  against sanctioned posts, 2.6.1 / 2.6.2 outcomes and attainment, 5.1.1 scholarships, 6.2.3 e-governance areas).
- NAAC announced Binary Accreditation and Maturity-Based Graded Levels in 2025; their final manuals were still not
  published when this was written (see `docs/OBE_REFERENCE.md` section 4). So the metric list is **configuration**, a
  named framework in `naac/frameworks.py`, never mixed into the counting code. A new NAAC format is a new framework.
- Metric titles in the pack are our own short wording, not NAAC's text. The pack says which framework it follows and
  tells the IQAC to check it against NAAC's current manual before filing.

## Decisions (defaults)

| # | Decision | Default |
|---|---|---|
| N1 | Academic year | 1 July to 30 June, named "2025-26". The year list comes from the terms that exist. A term belongs to every year it overlaps. |
| N2 | Who | College admin and Management / Principal see the page and download. Only the college admin types the figures the ERP does not hold. Teachers, heads, accounts, students: 403. (No IQAC role yet; when it is built it gets the admin's rights here.) |
| N3 | Full-time teachers | Every active teacher login. The ERP does not record part-time or guest status: the pack says so. |
| N4 | Students in the year | Distinct students enrolled in any class of a term in that year, unless withdrawn before the year began. |
| N5 | Students admitted in the year | Students of batches whose start year is the year's first year (e.g. batch 2025 for 2025-26). |
| N6 | Outgoing (final-year) students | Students of batches whose programme ends in that year: start year + years of the programme - 1 = the year's first year. |
| N7 | Figures typed by the college admin | Per year: sanctioned seats (2.1.1), sanctioned teaching posts (2.4.1), full-time teachers with a PhD (2.4.2), total teaching years of full-time teachers in this college (2.4.3). Whole numbers, 0 to 100,000, with an optional note. Audited. Empty means "not entered", never 0. |
| N8 | Percentages | Worked out only when both numbers exist; otherwise "enter X first". Rounded to 2 places. |
| N9 | Scholarships (5.1.1 / 5.1.2) | Approved concessions whose concession entries fall in the year: reason "Government scholarship" counts as government (5.1.1), every other reason as the college's own (5.1.2). Students counted once per group; amount = the concession entries in the year, less any reversal. |
| N10 | Outcomes stated (2.6.1) | Courses taught in the year with at least one CO, out of all courses taught in the year; the courses without COs are listed. |
| N11 | Attainment (2.6.2) | One row per class taught in the year with its CO levels and course PO values, worked out live with the regulation's current rule (as the CO-PO pages). And programme PO attainment of each outgoing batch. Download only (it is slow for big colleges). |
| N12 | E-governance (6.2.3) | An area counts when the ERP holds that year's records of it: Administration (attendance taken), Finance and accounts (receipts), Student admission and support (students admitted through the ERP or messages to parents), Examination (internal assessments locked). The answer is "A. All 4", "B. Any 3", "C. Any 2", "D. Any 1" or "E. None". |
| N13 | The download | One Excel file: Read me, Summary (every metric, value, source "ERP" or "Typed by the college", how it was counted), then one sheet of supporting rows per metric (NAAC's "data template"). Cells that could start a formula are made safe. Every download is an audit entry with the year. |

## Acceptance checks

1. **Golden year.** A college with known data shows, for 2025-26: programmes, courses, students, admitted, outgoing,
   full-time teachers, the student : teacher ratio "N : 1", elective programmes, COs stated, scholarships and the
   e-governance answer, each the exact expected value, on the page and in the Summary sheet.
2. **Year edges.** A class of a term that ends on 30 June 2026 counts for 2025-26 and not 2026-27; a student withdrawn
   before 1 July 2025 is not counted for 2025-26.
3. **Typed figures.** Without them the percentages say what to enter; after the admin types sanctioned seats 60 and
   posts 10, 2.1.1 and 2.4.1 show the right percentages. Clearing a figure makes it "not entered" again, not 0.
   Each change is an audit entry with who.
4. **Only the admin types figures.** Management, teachers, heads, accounts and students cannot post them (403); a
   negative or huge number is refused with a message and nothing saved.
5. **Who can look.** Admin and Management get the page and the file; teacher, head, accounts and student get 403.
6. **Scholarships.** A government concession and a merit concession for two students in the year give 1 and 1
   students and the right rupee amounts; a rejected concession, and one whose entries are in another year, are not
   counted; a reversed concession entry is netted out.
7. **The file.** Has the Read me (framework name, year, "check against NAAC's current manual"), Summary and the
   supporting sheets; a student named `=HYPERLINK(...)` comes out as text; the download is an audit entry with the year.
8. **College B.** College B's page and file contain nothing of College A.
9. **Speed.** The page's query count does not grow with the number of students or classes.
10. **Framework is configuration.** Every metric in the framework has a code, a title and a counting function; a test
    walks the framework and fails if a metric has no value on the page.

## Not in this round

NIRF data, AISHE upload format, the 1.3.x experiential learning metrics (no project/field-work kind of course yet),
reserved-category seats (no category field on students), research, extension and placement metrics (no such data),
qualitative metrics (written by the IQAC), Binary / MBGL formats until NAAC publishes them, an IQAC role.

## As built (2026-12-11, branch `feat/naac-exports`)

- New tenant app `naac` (audited): `YearFigure` for the four typed figures; `services.py` (years, counts, supporting rows);
  `frameworks.py` (the RAF AQAR metric list, 17 metrics); `workbook.py` (the Excel pack); `/naac/` (page, year picker,
  figures form), `/naac/figures/` (college admin, POST), `/naac/export/` (download, audited). In the menu for the college
  admin and Management.
- The Excel file: Read me, Summary, programmes, courses, students, teachers, scholarships, course attainment (CO levels
  and course PO values per class), programme attainment of outgoing batches, e-governance.
- Only an approved concession ever gets ledger entries, so the scholarship count reads the concession entries of the year
  and their reversals directly.
- 10 tests in `naac/tests/test_naac.py`; 847 tests in all. 19 rules broken on purpose, each caught (one test was added for
  a term that crosses 1 July; two breaks were equivalent and one branch was dead code, removed). Checked on the demo
  college: typed 60 seats and 4 posts, 2.1.1 and 2.4.1 filled in, the download works.

Before filing a real AQAR: the IQAC checks the figures against NAAC's current manual, and types the four figures each year.
