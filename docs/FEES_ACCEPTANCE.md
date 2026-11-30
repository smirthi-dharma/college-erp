# Pilot item 6: fees and Razorpay. Acceptance checks

**Status: APPROVED 2026-11-30 with the proposed defaults below** (go-ahead: "continue building the erp"). Builds on
`docs/FEES_DESIGN_NOTES.md` (each college's own Razorpay account, money never passes through us). Any decision can still be
changed; the change is then made in code and here.

Built in two parts, one PR each:
- **Part 1, `feat/fees-core`**: Accounts role, heads, structures, charges, concessions, fines and waivers, counter payments
  (cash, cheque, DD, bank transfer, UPI to the college QR), receipts and cancellation, dues and day-end reports, the student's
  fees page. Checks 3 (counter and student parts), 6, 7, 9, 10, 16, 17, 19, 20, 21, 25, 26, 27.
- **Part 2, `feat/fees-online`**: Razorpay keys, Checkout, webhooks, parent payment links, refunds, reconciliation, dashboard
  tile, Student 360 card, opening-balance import, demo data, receipt PDF download. Checks 1, 2, 4, 5, 8, 11-15, 18, 22-24, 28.

## Part 1 as built (2026-11-30, branch `feat/fees-core`)

New tenant app `fees` (audited; the ledger is append-only in the model and by a database trigger), role "6" Accounts
(lands on `/fees/`, refused everywhere else), pages under `/fees/`. 44 tests in `fees/tests/`; five guards were broken on
purpose and the tests caught each (student reading another's receipt, fine-first order, admin-only actions, optional heads,
waivers).

| Check | Proved by |
|---|---|
| 3 (fees pages only for the right roles; students only their own) | `test_pages.AccessTests` (incl. a walk of every non-fees URL as Accounts), dashboard `MAY_OPEN` walk for Management |
| 6 structures, locked instalments, optional heads | `test_rules.ChargingTests` |
| 7 concessions need the college admin | `test_rules.ConcessionTests`, `AccessTests.test_only_the_college_admin_...` |
| 9 counter payment, allocation, receipt | `test_golden`, `test_rules.FineAndAllocationTests`, `test_pages.CounterTests` |
| 10 cheque pending, cleared, bounced | `test_golden`, `test_rules.ReceiptTests`, `CounterTests.test_a_cheque_bounces_...` |
| 16 receipt numbers | `ReceiptTests` (per financial year, prefix, unique in the database; counter row locked while numbering). A true two-request race is not run (tests run inside one transaction) |
| 17 cancelling | `ReceiptTests.test_cancelling_...`, `CounterTests.test_the_admin_cancels_...` |
| 19 fine waiver | `FineAndAllocationTests.test_waiving_a_fine` |
| 20 dues report and Excel (audited) | `test_pages.ReportTests` |
| 21 day-end collection | `ReportTests.test_day_end_totals_...` |
| 25 golden example | `test_golden.GoldenExampleTests` |
| 26 query counts | `ReportTests` (dues report and counter page: same queries for any number of students or receipts). The 3,000-student timing is not measured yet |
| 27 phone counter | One-column form with a large button; **not yet timed on a phone** |

Also: deleting a student who has fee records is refused with a message (it used to be a crash). Isolation: College B's
Accounts user gets 404 for College A's receipts and students (`IsolationTests`).

## What it is

The college office sets what each student owes, takes money at the counter or online through the college's own Razorpay
account, issues receipts, and sees who has paid and who has not. Students see and pay their dues; the principal sees the
totals. Every rupee is in a ledger that can be reconciled against Razorpay and against the cash in the drawer.

## Decisions to make (proposed defaults)

| # | Question | Proposed |
|---|---|---|
| D1 | Who runs fees day to day? | A new role **"6" Accounts** (office staff). Many users, created by the college admin. Can set structures, take payments, issue and cancel receipts. College admin can do everything Accounts can. |
| D2 | How is a fee structure attached to students? | Per **Programme + Batch** (admission year), with optional overrides per student (concession). Regulation is not needed for fees. |
| D3 | Fee heads | Free list per college (Tuition, Exam, Lab, Bus, Hostel, ...). Each head is **mandatory** or **optional** (optional heads are assigned to chosen students, e.g. bus). |
| D4 | Instalments | Each structure has 1-n instalments, each with a due date and an amount per head. Semester-wise or yearly is just how the college sets them up. |
| D5 | Concessions and scholarships | A fixed amount or a percent off one head or the whole instalment, with a reason (merit, sibling, staff ward, government scholarship, management quota). Approved by the college admin only; Accounts can request. |
| D6 | Late fine | Configurable per structure: none, a flat amount after the due date, or per day with a cap. Calculated when shown, frozen into the ledger only when paid. Fine can be waived by the college admin, with a reason. |
| D7 | Part payments | Allowed. Money goes to the oldest due instalment first, fine first within an instalment, then heads in the order the college set. |
| D8 | Offline modes | Cash, cheque, demand draft, bank transfer/NEFT, UPI to the college's own QR. Cheque/DD stays **"pending clearance"** until marked cleared or bounced; a bounce reverses it and the due comes back. |
| D9 | Online | Razorpay Checkout (UPI, cards, netbanking, wallets as the college enabled them) from the **student's login**. Parents pay through a **secure link sent by WhatsApp** (D10). |
| D10 | Parent payment link | A one-time link, valid 7 days, that shows only the student's name, roll number and amount due. No login. Can be turned off per college. **As built:** our own link (random 256-bit token) that opens the same Razorpay Checkout as the student's page, instead of Razorpay Payment Links, so one code path credits every online payment. Accounts copies the link and sends it; sending it by WhatsApp comes with fee reminders (7b). |
| D11 | Receipt numbers | Per college, per financial year (April-March), no gaps, with a prefix the college sets: `RCPT/2026-27/000123`. A cancelled receipt keeps its number and is marked "Cancelled". |
| D12 | Receipt format | A printable HTML page (**as built:** "Save as PDF" from the browser's print; no generated PDF file for the pilot, like the principal dashboard), with the college name, address and logo, and the words "This is a computer-generated receipt". No GST lines for the pilot (education fees are mostly exempt; to confirm with the college's auditor). |
| D13 | Refunds | We **record** refunds (amount, reason, mode, reference). Online refunds are made by the college in its Razorpay dashboard, and the webhook updates our record. No refund button that moves money from our side. |
| D14 | Test and live keys | Staging accepts only `rzp_test_` keys; production accepts only `rzp_live_` keys. The mode is shown on every fees page as a coloured band. |
| D15 | Opening balances | An Excel import of each student's dues carried over from the old system (one row per student per head), once per college, with preview and rollback like the bulk import. |
| D16 | Reminders | WhatsApp fee-due reminders are **out of this item**; they come with pilot item 7b and use this item's "dues" service. |

## Who sees what

| Role | Fees access |
|---|---|
| College admin | Everything, plus Razorpay keys, approve concessions, waive fines, cancel receipts |
| Accounts (new, D1) | Structures, assignments, counter payments, receipts, reports; request concessions; no keys |
| Management / Principal | Read-only totals, dues and collection reports, Excel export (audited) |
| Teacher, HoD | No fees pages (403) |
| Student | Own dues, own receipts, pay online |
| Parent (no login) | Only through the payment link (D10) |

## Data rules (apply to every check)

- Amounts are integers in **paise**; no floats anywhere in fees code (a test scans the fees app for `FloatField`/`float(`).
- The **ledger is append-only** (DB trigger, like the audit log): a charge, payment, concession, fine, waiver, reversal or
  refund is a new row; nothing is updated or deleted. A student's balance is always the sum of their ledger.
- Every write is in the audit log; key values never appear in the audit log, logs, error pages, HTML or Sentry.
- Razorpay calls use only the current college's keys; there is no setting for a platform key.

## Acceptance checks

**Tenant isolation and access (written first)**
1. College A cannot create, read, verify or refund a payment with College B's keys; a test asserts every Razorpay client is
   built from the current tenant's `CollegeSecret` and raises when none is set.
2. A webhook sent to College A's host with College B's signature is rejected (400) and changes nothing; a valid webhook for an
   order id that belongs to another college changes nothing.
3. Each fees URL gives 403 to teacher, HoD and other students; Management gets 403 on every write URL (added to the URL-walk
   test); a student sees only their own dues and receipts, by URL guessing too.
4. A parent payment link shows only that student's name, roll number and amount; an expired, used or tampered link gives 404;
   links cannot be enumerated (random token, at least 128 bits).

**Setting up**
5. College admin saves Razorpay key id, secret and webhook secret; a harmless authenticated call checks them and the page says
   plainly if they fail; afterwards only the last four characters are shown; a test key on production and a live key on staging
   are refused (D14).
6. Accounts creates heads, a structure for a Programme + Batch with instalments and due dates, and optional heads for chosen
   students; changing a structure after charges exist only affects instalments not yet charged, and says so before saving.
7. Concession requested by Accounts appears for approval; only the college admin approves; once approved it is a ledger entry
   with its reason and approver.
8. Opening-balance import: preview, all-or-nothing, rollback while no payment touches those dues, same row limit as bulk import.

**Taking money**
9. Counter payment in cash: Accounts picks a student, sees dues by instalment with today's fine, enters an amount, gets a
   receipt with the next number; allocation follows D7 exactly (golden example below).
10. Cheque: receipt says "pending clearance", balance shows it separately; marking it bounced reverses it and the due and fine
    return; marking it cleared changes nothing else.
11. Online by a student: an order is created for the amount chosen (not more than the due, not less than ₹1), Checkout opens,
    on success the signature is verified server-side and the receipt is shown. Payment is credited **once** whether the browser
    return, the webhook, or both arrive, in any order, any number of times.
12. A paid webhook for an order the student closed the browser on still credits the payment and issues the receipt.
13. A failed or abandoned payment leaves no receipt and no ledger entry; the student can try again.
14. Amount mismatch (webhook amount differs from the order) is not credited and is flagged for the college admin.
15. Parent link (D10) payment is credited to the right student and instalment, the same as 11-12.

**Receipts and corrections**
16. Receipt numbers are gapless and unique per college and financial year, also under two counter payments at the same moment
    (concurrency test); numbering restarts on 1 April.
17. Cancelling a receipt (college admin only, with a reason) adds a reversal; the number stays, the receipt shows "Cancelled";
    an online receipt cannot be cancelled, only refunded (D13).
18. Refund webhook from Razorpay records the refund against the original payment; a manual refund record needs a reference.
19. Fine waiver needs the college admin and a reason and appears on the next receipt.

**Reports**
20. Dues report: per student, per instalment, filter by programme, batch, section, head, overdue only; Excel export audited.
21. Day-end collection report: totals by mode and by user for a date; cash total matches the sum of cash receipts.
22. Razorpay reconciliation: for a date range, every captured Razorpay payment (fetched with the college's keys) matches one of
    our credits and vice versa; mismatches listed.
23. Principal dashboard fees tile replaces "Not available yet": collected this term, due, overdue count, with the same numbers
    as the dues report (reconciliation test).
24. Student 360 fees card shows the balance and the last five receipts (college admin, Accounts, Management, the student).

**Quality**
25. Golden example test: one structure with two instalments, a concession, a late fine, a part payment, a bounced cheque and an
    online payment gives the exact balances and allocations written in the test.
26. Query counts fixed for the dues report and the counter screen regardless of student count; dues report for 3,000 students
    renders in under 1 second locally.
27. Counter screen usable on a phone (one column, large buttons) and a full counter payment takes under 30 seconds.
28. Demo data: `seed_demo` adds a structure, dues and a few receipts; Razorpay test mode works end to end on staging with test keys.

## Golden example (for checks 9 and 25)

Structure for B.Tech CSE 2026 batch: Tuition ₹40,000 + Exam ₹2,000 per instalment; instalment 1 due 15 Jul, instalment 2 due
15 Dec. Fine ₹50 per day after the due date, cap ₹1,000. Student has a 25% tuition concession (₹10,000 per instalment).

- Instalment 1 due: 30,000 + 2,000 = **₹32,000**.
- Pays ₹20,000 cash on 10 Jul: Tuition gets ₹20,000 (order Tuition, Exam). Left: Tuition 10,000, Exam 2,000.
- Pays ₹12,300 by cheque on 20 Jul (5 days late, fine ₹250): fine 250, Tuition 10,000, Exam 2,000, ₹50 extra goes to
  instalment 2 Tuition.
- Cheque bounces on 23 Jul: all of it is reversed; due is Tuition 10,000 + Exam 2,000 and the fine runs again from 15 Jul.
- Pays online ₹12,400 on 25 Jul (10 days, fine ₹500 frozen): fine 500, Tuition 10,000, Exam 1,900; Exam ₹100 still due.

The test asserts every figure above and that the receipts are numbered 1, 2, 3 with receipt 2 not cancelled but reversed by
the bounce.

## Not in this item

WhatsApp reminders (7b), GST invoices, Tally export, hostel/transport fee automation, payment plans per student beyond
concessions, auto-debit/e-mandate, BBPS (Bharat Connect) biller listing. Each can be a later item.

## Part 2 as built (2026-11-30, branch `feat/fees-online`)

Razorpay through a small client of our own (`fees/razorpay.py`, no SDK): keys from the current college's encrypted
`CollegeSecret` rows only, every call through one function that tests replace. Checkout opens from a static script
(`fees/static/fees/checkout.js`, no inline script); the Content-Security-Policy now allows `checkout.razorpay.com` (script,
frame), `api.razorpay.com` (frame, form target). `RAZORPAY_MODE` (`test` by default, `live` only on production) decides which
keys are accepted. Three new public pages, each protected by something other than a login: the Razorpay webhook (the
college's webhook secret), Razorpay's browser return (the payment signature, then the payment fetched from Razorpay), the
parent link (the token). 26 more tests (`fees/tests/test_online.py`, `colleges/tests/test_seed_demo.py`); six guards were
broken on purpose and each was caught (webhook signature, paying twice, amount mismatch, expired or used links, the
Checkout signature, test keys on a live server).

| Check | Proved by |
|---|---|
| 1 only the current college's keys; none, no charge | `KeysTests.test_orders_use_only_...`, `test_without_keys_...` |
| 2 webhook with another college's signature or order | `WebhookSafetyTests` |
| 4 parent link shows only name, roll no., amount; expired, used, tampered, switched off: 404 | `ParentLinkTests` |
| 5 keys checked with Razorpay before saving, last four only, test/live per server | `KeysTests` |
| 11, 12 credited once, browser return or webhook, any order and number of times | `PayingTests.test_a_student_pays_...`, `test_the_webhook_alone_...` |
| 13 failed or abandoned: no receipt | `PayingTests.test_failed_or_abandoned_...` (an unsigned failure report changes nothing) |
| 14 amount mismatch not credited, flagged | `PayingTests.test_an_amount_mismatch_...` |
| 15 parent link payment | `ParentLinkTests.test_the_link_shows_...` |
| 17 an online receipt cannot be cancelled, only refunded | `RefundTests` |
| 18 refunds: Razorpay webhook once; manual refund needs a reference; the amount comes back as due | `RefundTests` |
| 22 reconciliation | `ReconcileAndTileTests.test_reconciliation_...`, page `/fees/reconcile/` |
| 23 dashboard tile equals the dues report | `ReconcileAndTileTests.test_the_dashboard_tile_...`, dashboard tests |
| 24 Student 360 fees card (admin, Management, the student; not teachers) | `student360` test 13 |
| 28 demo data | `SeedDemoFeesTests` (`seed_demo` adds an Accounts login, a structure, a concession and receipts, once) |

Money paid online beyond what is due now (because it was paid at the counter meanwhile) is credited in full: what is due
is allocated, the rest shows on the receipt as excess and on the reconciliation page, to be refunded in Razorpay.

**Check 8, opening balances, built 2026-11-30 (branch `feat/opening-balances`):** Fees > Opening balances (college admin
only). Template download; one row per student per head (`roll_number` or `email`, `head`, `amount`, optional `note`), at most
2,000 rows, read with the bulk import's safe reader. Every row is checked and listed with its problems (unknown student or
head, deactivated student, batch without a fee structure, bad amount, the same student and head twice in the file or already
imported); the file is applied all or nothing after a preview. Each import gets an "Opening balance" instalment per
structure, due on the date chosen at upload, with or without the structure's late fine (default: without). Concessions and
charging a structure never touch it, and it cannot be edited. Rolling back reverses the charges and is refused once a
payment, fine, waiver or concession has touched them. 8 tests (`fees/tests/test_opening.py`).

**Not done:** a real payment through Razorpay's own test mode, which needs the
college's Razorpay test keys; everything above runs against a stand-in for Razorpay.
