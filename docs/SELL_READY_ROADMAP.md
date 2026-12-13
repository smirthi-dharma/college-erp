# From pilot to sellable: gap analysis and roadmap

Draft 2026-11-30. Inputs: the repo on `main` (after PR #36, full test suite green), the project notes, the docs folder,
and public market pages read on 2026-11-30. The external review PDF ("College ERP repo review cons and gaps") is
**not yet folded in**: macOS blocked reading it from WhatsApp's folder. Add its points to section 4 once it is
copied into the repo folder.

## 1. Where the product stands

| Area | State |
|---|---|
| Platform | Multi-tenant (schema per college), RBAC on every URL with a deny-by-default test, append-only audit log, 2FA platform admin, login lockout, CSP, private photos, encrypted secrets with key rotation, backups to R2 with restore drill, Sentry without personal data, `/healthz`, Docker stack. Stronger than most Indian competitors on security. |
| Pilot items built | 1 Institution setup, 2 Bulk import, 3 Student 360, 4 Attendance + shortage, 7a WhatsApp absence digest, 8 Principal dashboard, PWA. |
| Pilot items missing | **5 CO-PO attainment** (part 1 built 2026-12-01 with defaults; SEE, rubrics, surveys, NBA/NAAC exports left), **6 Fees + Razorpay** (notes only), 7b fee and marks WhatsApp alerts. |
| Not proven in the field | No staging server live, no real Android phone test, no 30-second attendance timing, no real principal has used it, no Meta test-number run. |
| Non-negotiables open | DPDP: parent logins and retention-based deletion (export, requests and erasure built 2026-12-08), monthly restore test actually run on staging, CSP `unsafe-inline`. |

## 2. The market (what a college compares us against)

- **Price floor is low.** Indian college ERPs publish roughly ₹35-70 per student per year on top of a ₹10,000-20,000
  flat fee (e.g. collegesoftware.in), and list 30+ modules: fees, exams, timetable, transport, hostel, library, HR,
  payroll, accounts, admissions enquiry, certificates/TC, biometric sync, mobile apps.
- **Accreditation players** (Camu, TCS iON Digital Campus, Linways, Academia/Serosoft, Creatrix) sell NAAC/NBA/NIRF
  reporting and OBE; most hide prices and need long implementations.
- **NAAC is changing.** Binary accreditation plus Maturity-Based Graded Levels 1-5 was approved in 2024 and announced
  as launching; colleges still need an IQAC and an AQAR every year, and AISHE data to register. Data that is complete
  and recorded on time is what the new framework rewards.
- **What buyers ask in a demo:** a live fee receipt and day-end reconciliation, phone use by faculty, which modules are
  in the quoted price, NAAC report output.

**Implication.** We cannot win on module count or price against ₹35/student vendors. We win on: accreditation
evidence that builds itself from daily work (CO-PO + attendance + audit trail), 30-second attendance, WhatsApp to
parents, and trust (data isolation, DPDP, audit). But a college will not buy without **fees** and **exam marks**,
and a NAAC-ready claim needs **CO-PO and AQAR-style exports**.

## 3. What "ready to sell" means (the bar)

A first paying college can be onboarded by us in under a week, run fees and attendance for a full term, get CO-PO
reports for its IQAC, and we can support it without touching the database by hand.

## 4. Gaps to close, in order

### Tier A: must have before the first invoice
1. **Fees + Razorpay** (pilot 6). Structures, instalments, concessions, fines as config, Razorpay per college, cash/cheque
   entry, receipts with numbering, reconciliation, dues report, defaulter list. Biggest buying reason.
2. **CO-PO attainment** (pilot 5). Needs the five faculty answers in `docs/CO_PO_DATA_MODEL.md`; we can build with the
   documented defaults (all configurable) and adjust later.
3. **Staging live + field proof.** Hostinger/Coolify staging up, real-phone attendance timing, Meta test number run,
   one principal walk-through.
4. **College onboarding without a shell.** BUILT 2026-12-01 (`docs/ONBOARDING_ACCEPTANCE.md`); plan, student cap and login invitations for imported users BUILT 2026-12-08 (`docs/INVITATIONS_ACCEPTANCE.md`). Platform admin page: create college, subdomain, first admin, plan,
   student cap, suspend; set-password e-mails for imported users.
5. **DPDP basics.** BUILT 2026-12-08 (`docs/DPDP_ACCEPTANCE.md`): public privacy notice, requests with answer dates, Excel copy of a student's data, erasure by anonymisation. Privacy notice, data export for a student/guardian, deletion/anonymisation request flow, data
   processing agreement template.
6. **Commercial pack.** Terms of service, DPA, SLA, price sheet, onboarding checklist, support channel.

### Tier B: needed to compete in demos (first 3-6 months of selling)
7. Fee reminders and marks alerts on WhatsApp (pilot 7b): **built** (fee reminders 2026-11-30, marks alerts 2026-12-11, `docs/MARKS_ALERTS_ACCEPTANCE.md`); Meta template approval pending.
8. Internal exams: question-wise marks entry (shared with CO-PO), result publishing for internals.
9. NAAC/AQAR and NIRF data exports from data already held. NAAC AQAR data pack **built** 2026-12-11 (`docs/NAAC_ACCEPTANCE.md`); NIRF not yet.
10. HoD scope: **built** 2026-12-08 (`feat/hod-scope`, `docs/HOD_ACCEPTANCE.md`: a head is a teacher named on the department). IQAC coordinator role: **built** 2026-12-13 (`feat/iqac-role`, `docs/IQAC_ACCEPTANCE.md`: teachers the college admin ticks as IQAC members get the NAAC data pack, CO-PO of every class and batch, and the attainment rules).
11. Timetable and holidays (also makes "sections not marked" accurate).
12. Certificates: bonafide, TC, ID card PDFs. Bonafide and TC **built** 2026-12-11 (`docs/CERTIFICATES_ACCEPTANCE.md`); ID cards not yet.

### Tier C: later, on demand
Admissions/enquiry CRM, university exam/results, library, hostel, transport, HR/payroll, Tally export, biometric
sync, Play Store TWA, LMS links.

## 5. Proposed sequence (one branch + PR each, acceptance checks agreed first)

| Order | Branch | Depends on |
|---|---|---|
| 1 | `docs/fees-acceptance` then `feat/fees` | Answers to the questions in `FEES_DESIGN_NOTES.md` |
| 2 | `feat/obe-co-po` | Faculty answers, or approval to use documented defaults |
| 3 | `feat/platform-onboarding` | none |
| 4 | `feat/dpdp-rights` | none |
| 5 | staging deploy + field tests | a VPS and domain |
| 6 | `feat/whatsapp-fee-marks-alerts` | 1, 2 |
| 7 | `feat/naac-exports` | 2 |
