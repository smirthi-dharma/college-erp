# Certificates (bonafide and transfer certificate): acceptance checks

Status: APPROVED with defaults (2026-12-11). Roadmap Tier B item 12. Branch `feat/certificates`, stacked on
`feat/naac-exports`.

## Why

Every college office writes bonafide certificates daily (bank loans, scholarships, passports, bus passes) and a transfer
certificate (TC) for every student who leaves. Today that is a Word file retyped each time, a paper register for the
number, and no way for a bank or another college to check that a certificate is real. The ERP already knows the student,
programme, batch, parent and fees.

## Decisions (defaults)

| # | Decision | Default |
|---|---|---|
| C1 | Kinds | Bonafide certificate and transfer certificate. ID cards and conduct certificates later. |
| C2 | Who | The college admin issues and cancels. Management / Principal can see the register and open certificates (read only). Teachers, heads, accounts, students: 403. |
| C3 | Number | Gapless per kind and academic year (1 July to 30 June): `BC/2026-27/0001`, `TC/2026-27/0001`. A cancelled number stays used and is shown as cancelled. |
| C4 | What is printed is frozen | The text and every field (name, roll number, parent, programme, year of study, dates, purpose) are saved when the certificate is issued. Later changes to the student never change an issued certificate. |
| C5 | Bonafide text | "This is to certify that {name} (roll no. {roll}), {son / daughter} of {parent}, is a bonafide student of this college, studying in the {n} year of {programme} (batch {year}) during the academic year {year}. This certificate is issued on request for the purpose of {purpose}." The parent clause is left out when there is no primary guardian or no gender; "son / daughter" comes from the student's gender. Purpose: bank loan, scholarship, passport, bus / rail concession, internship, other (typed, up to 100 characters). |
| C6 | Year of study | Academic years since the batch started, plus 1, never above the programme's length. |
| C7 | TC fields | Admission (batch start year), date of leaving, last programme and year of study, reason for leaving (course completed / discontinued / transfer / other, typed), conduct (default "Good", editable), remarks. |
| C8 | One TC per student | A second TC needs the first to be cancelled (with a reason). |
| C9 | Warnings, not blocks | Issuing a TC shows, before confirming, the fees still due and the classes the student is still enrolled in. The admin may issue anyway: the college decides (some state rules forbid withholding a TC for fees). |
| C10 | Cancel | The college admin cancels with a reason (5-300 characters). The certificate then prints "CANCELLED" and the check page says so. Nothing is ever deleted. |
| C11 | Anyone can check it | Every certificate carries a check code (12 characters, random). `/verify/<code>/` (no login) shows only: college, kind, number, student name, issue date, and valid / cancelled. Wrong codes give the same "not found" page. The code page is never indexed (`noindex`). |
| C12 | Print | An A4 page with the college name, affiliation line, address, number, date, text, signatory ("Principal" by default) and the check line. Printed from the browser (no PDF library). |
| C13 | Settings | Per college: affiliation line, address (falls back to the fees address), place, signatory title. College admin only, audited. |
| C14 | Audit | Issue, cancel and settings are audit entries (the app is in `AUDIT_APPS`). Erasure under DPDP keeps the certificate register but replaces the frozen name and parent with "Erased", as for the rest of the student. |

## Acceptance checks

1. **Golden bonafide.** Stu One (male, roll 21CS001, father Mr Sib), batch 2025 of an 8-semester programme, issued on
   11 Dec 2026 for a bank loan: number `BC/2026-27/0001`, text exactly as C5 with "son of Mr Sib", "2nd year",
   "batch 2025", "academic year 2026-27", "bank loan".
2. **Numbers.** Three bonafides give 0001, 0002, 0003; a TC in the same year is `TC/2026-27/0001`; a cancelled
   certificate keeps its number and the next one is not reused; two issues at the same moment never share a number.
3. **Frozen.** After the student's name and section change, the issued certificate still shows the old ones.
4. **TC.** Issuing shows the fees due and the active classes as warnings and needs a confirm; the TC shows C7's fields;
   a second TC is refused until the first is cancelled.
5. **Cancel.** Needs a reason; the certificate shows CANCELLED; the check page says cancelled; nothing is deleted.
6. **Check page.** Works without a login, shows only C11's fields (no roll number, no parent, no date of birth), same
   page for a wrong code, `noindex`.
7. **Who.** Admin issues, cancels and sees all; Management sees the register and certificates but gets 403 on issue and
   cancel; teacher, head, accounts and student get 403 everywhere.
8. **College B.** College B cannot open College A's certificates by id, and College A's check code does not work on
   College B's address.
9. **Settings and print.** The print page shows the affiliation line, address, place and signatory from the settings;
   only the admin changes them; the change is audited.
10. **Audit and erasure.** Issue and cancel are audit entries with who; erasing the student replaces the frozen name and
    parent on their certificates and the check page then shows "Erased".

## Not in this round

ID cards, conduct / course-completion / migration certificates, QR codes, digital signatures, student self-service
requests, DigiLocker.

## As built (2026-12-11, branch `feat/certificates`)

- New tenant app `certificates` (audited): `CertificateSettings` (letterhead and signatory), `CertificateCounter` (locked
  while numbering), `Certificate` (frozen `fields` and `text`, check code; the database refuses a duplicate number and a
  second valid TC for a student).
- Pages: `/certificates/` (register, find a student by roll number or name), `/certificates/student/<id>/` (issue a
  bonafide or TC, with the fees and classes warnings), `/certificates/<id>/` (A4 print page, cancel), `/certificates/settings/`,
  and the public `/verify/<code>/`. In the menu for the college admin and Management; a "Certificates" link on Student 360.
- DPDP erasure now also replaces the name, parent and roll number frozen on the student's certificates.
- 16 tests in `certificates/tests/test_certificates.py`; 863 tests in all. 26 rules broken
  on purpose, each caught (five only after tests were added: academic year before July, "daughter of", no gender, and
  the cancel rules inside the service).
- Checked on the demo college: issued `BC/2026-27/0001` for Aarthi Kumar, printed it, the public check page says Valid.
  Found and fixed: in the dark theme the certificate text came out light grey on the white paper.

Note: the demo students have no gender recorded, so their certificates leave out "son / daughter of". Fill gender in
the import file for real colleges.
