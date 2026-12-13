# IQAC coordinator: acceptance checks

Status: APPROVED with defaults (2026-12-13). Roadmap Tier B item 10 (second half). Branch `feat/iqac-role`, stacked on
`feat/certificates`.

## Why

Every NAAC-accredited college must have an IQAC (Internal Quality Assurance Cell). Its coordinator, usually a senior
teacher, files the AQAR and owns outcome-based education: attainment targets, CO-PO reports, the NAAC data. Until now only
the college admin could open the NAAC data pack or change the attainment rule, so the coordinator had to borrow the admin's
login. That breaks the audit trail and gives them fees, imports and everything else.

## Decisions (defaults)

| # | Decision | Default |
|---|---|---|
| Q1 | Who | A teacher the college admin marks as an IQAC member on `/iqac/members/`. Any number of members. Like the head of department, it is not a separate login: the member keeps every teacher right. Only active teacher logins can be members. |
| Q2 | NAAC data pack | Members see the page, download it, and type the four figures, exactly like the college admin (decision N2 of `docs/NAAC_ACCEPTANCE.md`). |
| Q3 | CO-PO, reading | Members read every class's attainment and every batch's PO attainment in the college, and download their Excel files. The CO-PO home page lists them under "IQAC". |
| Q4 | CO-PO, writing | Members change the attainment rule of a regulation (levels, target, method, PO set): a new rule version, recorded with who. They never change another teacher's questions, marks or lock, never unlock, and change COs and the CO-PO map only where they could already (their department if they are its head). PSOs stay with the college admin. |
| Q5 | Not given | Student 360 of other students, fees, certificates, imports, messaging, users, the principal dashboard: unchanged (403 or the teacher's own view). |
| Q6 | Taking it away | Unticking a member removes the IQAC pages on their next page load. A deactivated teacher loses everything as before. |
| Q7 | Audit | Ticking and unticking are audit entries (who, when, which teacher). Downloads and typed figures are audited as before, with the member as the actor. |
| Q8 | Menu | Members see an "IQAC" section: NAAC data pack, CO-PO attainment (all classes). The college admin's menu gets "IQAC members". |

## Acceptance checks

1. **Naming members.** The college admin ticks staff1 on `/iqac/members/`; only active teachers are listed; the change is
   an audit entry with who. Nobody else can open the page (403).
2. **NAAC.** A member opens `/naac/`, downloads it (audit entry with the member's e-mail) and types a figure; a teacher who
   is not a member gets 403 on all three.
3. **CO-PO reading.** A member opens another department's class attainment, its Excel, and any batch's PO attainment; a
   plain teacher still gets 403 on those.
4. **Attainment rule.** A member saves a new rule for a regulation: version goes up, `created_by` is the member; a plain
   teacher gets 403.
5. **Never writing others' marks.** A member gets 403 on another teacher's assessment, marks, lock, snapshot and on
   unlock; and on PSOs.
6. **Nothing else opens.** A member gets the same answer as a plain teacher on Student 360 of a student they do not teach,
   fees, certificates, import, messaging and the principal dashboard.
7. **Unticking** removes all of the above on the next request.
8. **Menu.** A member sees the IQAC section; a plain teacher does not; the college admin sees "IQAC members".
9. **College B.** Marking a teacher in College A gives nothing in College B (another schema).
10. **Members page shows only teachers.** A Management, Accounts or student user cannot be made a member, even by a
    crafted post.

## Not in this round

IQAC meeting minutes, action-taken reports, stakeholder feedback surveys, a separate IQAC login without teaching.

## As built (2026-12-13)

- `Staff.iqac_member` (migration `main_app/0019`); `iqac/services.py`: `is_member` (an active teacher with the tick, cached per
  request), `require_admin_or_member`, `set_members` (saves one teacher at a time, so each change is an audit entry).
- `/iqac/members/` (college admin only); posted ids of anything but an active teacher are ignored.
- NAAC: `/naac/`, `/naac/figures/`, `/naac/export/` accept a teacher only as a member. CO-PO: `_offering` (read) and `_batch`
  accept members for any class and batch; `obe_rules` accepts members; writing marks, lock, unlock, snapshots, PSOs unchanged.
- The CO-PO home page has an "IQAC: the whole college" card; the sidebar has an "IQAC" section for members and "IQAC members"
  for the college admin.
- 11 tests in `iqac/tests/test_iqac.py` (checks 1-10 and a stale tick: a deactivated teacher or one moved to another role is
  no member). 874 tests in all. 17 deliberate breaks, 17 caught.
- Checked in a browser on the demo college: the admin ticked Demo Staff; Demo Staff then saw the IQAC menu, the NAAC page
  with the figures form, the Excel download and the rule page, and got 403 on IQAC members, fees and certificates.
