# Head of department: department-scoped pages. Acceptance checks

**Status: APPROVED 2026-12-08 with the defaults below** (go-ahead: "continue building the erp, do the next best").
Roadmap Tier B item 10 (`docs/SELL_READY_ROADMAP.md`): "HoD scope (own department only)". Until now the college admin did the
HoD's work (CO-PO map, on-duty review) and the "Head of department" login type (role "4") had no pages at all.

## Decisions (defaults)

| # | Question | Default |
|---|---|---|
| H1 | Who is a head? | **A teacher**, chosen by the college admin on the department's page ("Head of department"). The head keeps every teacher page (their own classes, attendance, marks) and gains the department pages below. One head per department; a teacher heads at most one. Changing the head is audited. |
| H2 | The old role "4" | Kept only so existing data stays valid; it has no pages and no page creates it. A head is a teacher (H1). |
| H3 | "Their department" | Students whose section belongs to a programme of the department; offerings of those sections; subjects of the department's programmes. |
| H4 | Department page `/department/` | Today, per section: classes held and marked, classes not marked yet; students in shortage; on-duty marks waiting for review; the department's classes with their teacher and CO-PO progress (COs defined, assessments). Read-only. |
| H5 | Student 360 | The head opens every student of the department with the **teacher's view** (no date of birth, address, guardian phones or fees: data minimisation). Every view is in the access log as always. |
| H6 | Attendance | The shortage report (and its Excel) for the department only. The head reviews **on-duty** marks for the department's classes (approve or reject), like the college admin. Condonation, attendance rules and substitutes stay with the college admin. |
| H7 | CO-PO | The head edits COs and the CO-PO map of the department's subjects, and reads attainment of every department class and batch (with Excel). The head cannot add assessments, enter marks or lock another teacher's class, cannot unlock, and cannot change attainment rules or PSOs (college admin). |
| H8 | Everything else | Unchanged: any other department's data is refused (403) and every other page keeps its rules. |

## Acceptance checks
1. The college admin sets a teacher as head of a department (and changes it); a teacher cannot head two departments; the
   change is audited; only the college admin can do it.
2. The head sees the department page with the right numbers for today; a teacher who is not a head gets 403; after the
   admin removes them as head, they get 403 too.
3. Student 360: the head opens a department student (teacher view, no private fields, logged) and gets 403 (logged as refused)
   for a student of another department; their own taught students still open as before.
4. Shortage report and its Excel list only the department's students; the head cannot widen it with another department's
   section or class.
5. The head approves and rejects on-duty marks of department classes and gets 403 for another department's; the
   decision is audited as before.
6. The head edits COs and the CO-PO map of a department subject and gets 403 on another department's subject; reads
   attainment of a department class taught by someone else (and its Excel) but gets 403 on adding an assessment, entering
   marks, locking, unlocking or saving a snapshot there; batch attainment opens for department batches only.
7. Sidebar: the head sees a "My department" section; other teachers do not.
8. College B never sees College A's departments or heads; no page gains a new public route.

## Not in this item
HoD approval of internal marks before publishing, HoD-run substitutes and timetable, leave approval, a department
Management-like dashboard for the principal, more than one head per department (deputy HoD), the IQAC coordinator role.

## As built (2026-12-08, branch `feat/hod-scope`)

- `Department.head` (migration `academics 0003`): one active teacher per department, a teacher heads at most one; set by
  the college admin on the department's page (only active teachers are offered); every change is in the audit log.
- `academics/hod.py` holds the department scope (students, sections, classes, subjects, batches). Every head rule is
  checked on the server, never only by hiding a link.
- `/department/` (heads only, 403 for any other teacher): today per section (students, classes marked, not marked yet,
  shortage, warning), on-duty marks waiting, and the department's classes with COs and assessments.
- Student 360: a head opens every student of the department with the teacher's view (no date of birth, address,
  guardian phones or fees); others are refused and logged as refused.
- Shortage report and Excel: department only; another department's section or class gives 403. On-duty review: the
  department's marks only; the rule is in `attendance.services.review_on_duty`, so no page can skip it.
- CO-PO: the head adds and removes COs and saves the CO-PO map of department subjects; reads attainment (and Excel) of
  every department class and batch; cannot add assessments, enter marks, lock, unlock or save a snapshot on another
  teacher's class. Their own classes keep every teacher right. The CO-PO home page has a "head of department" part.
- Sidebar: a "My department" section for heads (department today, shortage, on-duty review).
- 11 tests in `academics/tests/test_hod.py` (checks 1-8); 824 tests in all. 15 rules broken on purpose, each caught (the
  on-duty check was written twice, in the page and the service: now only in the service, tested directly). Checked in a
  browser on the demo college: setting the head, the department page, the sidebar, CO-PO home, shortage and on-duty.

Not done: a timetable (so "not marked yet" lists every class of the section, also those that do not meet today), the
IQAC coordinator role.
