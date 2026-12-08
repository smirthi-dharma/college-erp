# DPDP data requests and privacy notice. Acceptance checks

**Status: APPROVED 2026-12-08 with the defaults below** (go-ahead: "Yes, DPDP next", after "dont ask me").
Roadmap Tier A non-negotiable (`docs/PROJECT_NOTES.md`): "DPDP Act readiness: consent records, data export/deletion".
Consent records already exist (`ConsentRecord`, append-only). This item adds the notice, the rights requests, export and
erasure. It is engineering, not legal advice: the college (the Data Fiduciary) should have its own lawyer read the notice
text and the retention list before going live.

## Decisions (defaults)

| # | Question | Default |
|---|---|---|
| P1 | Who handles requests? | **The college admin** (the college is the Data Fiduciary; we are its Data Processor). Management, teachers and Accounts have no access. |
| P2 | Grievance contact | Each college enters its **grievance officer** (name, e-mail, phone) once; it is shown on the public notice. Optional step in the setup checklist. |
| P3 | Answer time | **30 days** from receipt (setting, 1-90; the DPDP Rules 2025 allow up to 90). Open requests past the date are flagged "overdue". |
| P4 | Kinds of request | Access (a copy of my data), correction, erasure, grievance. |
| P5 | Who can ask, how | A **student** raises a request from their own page ("portal"). Parents have no login yet, so the office records a parent's request (e-mail, paper, in person) for them. At most 5 open requests per student. |
| P6 | Copy of the data | One **Excel workbook per student**: profile, guardians, consent history, enrolments, attendance, marks, fees ledger and receipts, WhatsApp messages sent about them, their privacy requests, and who opened their record (role and date). Downloadable by the student (their own) and by the college admin; every download is in the audit log. |
| P7 | Erasure means | **Anonymisation**, not deleting rows: name, e-mail, phone, address, gender, photo, date of birth and roll number are replaced or cleared and the login is switched off for good. Kept, because the law or accreditation needs them: enrolments, attendance, marks, the fees ledger and receipts (tax and audit), consent evidence, the audit log and the record-access log. |
| P8 | When erasure is refused | While the student is still enrolled in a class (active enrolment), owes fees, or has a cheque or DD not yet cleared. The page says which. |
| P9 | Parents on erasure | A parent linked only to this student is anonymised too and the text of messages sent to them is cleared (date and delivery status kept). A parent shared with a brother or sister keeps their details and is only unlinked from this student. |
| P10 | Safety | Erasure is irreversible: the admin must type the student's roll number (or e-mail if there is none) to confirm; it is one transaction; a second erasure of the same student is refused. |
| P11 | Privacy notice | A public `/privacy-notice/` page per college (linked from the login page): what is collected, why, who receives it (WhatsApp/Meta, Razorpay, our hosting in India), how long it is kept, the rights, how to ask, the grievance officer, and the Data Protection Board of India. |

## Acceptance checks
1. The privacy notice opens without logging in, shows the college's name and grievance officer, and is linked from the login page.
2. The college admin records a request (any kind, channel, requester); its answer date is received + the setting's days; the
   list shows open requests first and flags overdue ones; it can be moved to in progress, completed or refused (refusing and
   completing need a note); every change is audited.
3. A student raises a request from their page (channel portal, relation self), sees their own requests and no one else's;
   a sixth open request is refused.
4. The export workbook has every sheet listed in P6 with this student's data only (no other student's marks, fees or
   messages), and each download leaves an audit entry. A student can download only their own.
5. Erasure replaces every personal field listed in P7, deletes the photo file, switches the login off, keeps the academic,
   fees and consent rows, and closes the linked request as completed.
6. Erasure is refused while P8's conditions hold, without the right confirmation, or a second time; nothing changes then.
7. Parents follow P9 (sole parent anonymised and their message text cleared; shared parent untouched and unlinked).
8. Every privacy page except the notice is refused to Management, teachers, Accounts and other students; College B never sees
   College A's requests or exports.
9. The audit log shows that personal fields changed, never their old values (names, phones) after an erasure.

## Not in this item
Parent logins and parent self-service requests, consent managers (registered under the Rules), the right to nominate,
automatic deletion after a retention period ends (only the WhatsApp message log has one), breach notification workflow,
erasure of staff members' data, a Data Protection Impact Assessment, a Hindi/Tamil notice.

## As built (2026-12-08, branch `feat/dpdp-requests`)

- New tenant app `privacy` (audited): `PrivacySettings` (grievance officer, answer days, extra notice text), `DataRequest`,
  `Erasure` (one per erased student, counts only). The audit log masks `requester_name` and `request_text` like other personal fields.
- Pages: `/privacy-notice/` (public, linked from the login page), `/privacy/` (college admin: requests, open first, overdue ones
  flagged, settings), `/privacy/requests/new/` and `/privacy/requests/<id>/`, `/privacy/students/<id>/export/` and `.../erase/`,
  `/privacy/me/` and `/privacy/me/export/` for the student. Links on Student 360 (admin), sidebar entries for admin and student,
  optional "Privacy contact" step in the setup checklist.
- The export has 12 sheets (About with recipients, Profile, Parents, Consent, Classes, Attendance, Marks, Fees, Receipts,
  WhatsApp messages naming the student, Privacy requests, Who opened your record by role and date).
- 11 tests in `privacy/tests/test_privacy.py` (checks 1-9); 14 rules broken on purpose (each blocker, confirmation,
  shared parent, message text, open-request limit, export scope, export audit, masking, login off, closed stays closed,
  note required, admin only) and each was caught. Checked in a browser on the demo college: notice, login link, student
  page with a request and own download (another student's export 403), admin list, request page, erase page showing the
  blockers, Student 360 links, setup checklist.

Known limits: the record-access log (`StudentAccessLog`) keeps the name as it was when the record was opened, because it
is append-only security evidence; consent records keep any scanned form. A message to a parent shared by siblings may name
both children, so it shows in both children's copies and is not cleared when one of them is erased.
