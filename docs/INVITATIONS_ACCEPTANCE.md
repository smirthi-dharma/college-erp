# Login invitations, plan and student cap (onboarding part 2). Acceptance checks

**Status: APPROVED 2026-12-08 with the defaults below** (go-ahead: "continue building the erp, do the next best").
Roadmap Tier A item 4 leftovers (`docs/SELL_READY_ROADMAP.md`): "set-password e-mails for imported users", "plan,
student cap".

Why now: the Excel import creates staff and students **without a password** (on purpose: we never choose or see one).
Django's "Forgot your password?" ignores such accounts, so today nobody but the first college admin can log in after an
import. That stops a college going live in its first week.

## Decisions (defaults)

| # | Question | Default |
|---|---|---|
| V1 | How do imported people get in? | An **invitation e-mail** with a one-time "set your password" link (the same page and token as the first admin's: valid 3 days, works once). |
| V2 | Who sends, to whom | The **college admin**, from `/invitations/`: pick a group (teachers, students of all or one section, Accounts, Management). Only active people who have **never set a password** are invited. |
| V3 | Limits | Up to 2,000 per click, sent in the background. Nobody is invited twice within 24 hours or more than 5 times in all. A single person can be sent one again from the list (same limits). |
| V4 | Lost invitation | "Forgot your password?" now also works for an active account that never had a password, so a person can help themselves. Switched-off (inactive) accounts still get nothing. |
| V5 | E-mail settings | From environment variables (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`), no Gmail hard-coded. In development without `EMAIL_HOST`, e-mails are printed to the console. The sender name is the college's name. |
| V6 | Records | Each invitation is a row (who, when, sent by, sent or failed with the error). The list shows each person as never invited / invited on a date / password set. Each batch is one audit entry. No link or token is ever stored. |
| V7 | Plan and student cap | Our platform admin sets a plan (Pilot or Annual) and a student cap per college (empty = no cap) when onboarding and later from the colleges list. Counted: active students. Import and "Add Student" refuse **new** students beyond the cap with a clear message; updating existing students always works. The college admin sees "N of cap students" on the setup checklist, with a warning from 90%. Changes are in the college's audit log. |

## Acceptance checks
1. An imported teacher with no password gets an invitation, sets a password through the link and logs in; the link then
   no longer works.
2. Sending to "students of section A" invites exactly the active students of that section who never set a password; people
   with a password, switched-off accounts and other sections get nothing.
3. A second click within 24 hours sends nothing new; after the 5th invitation a person is never invited again; "send again"
   for one person obeys the same limits.
4. A failed e-mail is recorded as failed with the error and does not stop the rest of the batch.
5. "Forgot your password?" sends a reset e-mail to an active imported user who never set a password, and nothing to an
   inactive one.
6. Only the college admin opens `/invitations/` (others 403); College B's admin cannot invite College A's people; the
   e-mail's link points at the person's own college address.
7. With a cap of N and N active students, an import adding a student is refused with the cap in the message (an import that
   only updates is accepted) and "Add Student" is refused; raising the cap lets them through.
8. The platform admin sets plan and cap on onboarding and edits them later; each change is in the college's audit log; the
   setup checklist shows the count and the warning from 90%.

## Not in this item
SMS or WhatsApp invitations, a printable password sheet (we never hold passwords), billing and invoices, automatic
pause when the subscription ends, per-plan feature switches.

## As built (2026-12-08, branch `feat/login-invitations`)

- New tenant app `invitations`: `Invitation` rows (a log: user, time, sender, sent or failed with the error; never the link),
  `/invitations/` for the college admin (per-group counts of active / password set / waiting, send to a group or one section,
  the waiting list with "Send" / "Send again"), a Celery task that sends in the background. If the background worker cannot
  be reached, up to 50 invitations are sent while the page waits; a bigger batch is refused with a message and nothing is
  sent (found in the browser check: it used to fail with an error page). One audit entry per batch, written only once the
  sending is under way.
- "Forgot your password?" (`/accounts/password_reset/`) uses a form that also finds active accounts that never had a
  password; switched-off accounts still get nothing.
- E-mail settings now come from the environment (`.env.example`, `docs/STAGING_SETUP.md`); the console backend is used
  in development when `EMAIL_HOST` is empty. The Gmail SMTP settings inherited from the base project are gone.
- `College.plan` and `College.student_cap` (public migration `colleges 0004`): set on the onboarding form and from the
  colleges list (with each college's active student count); audited in the college's log. `colleges/caps.py` is used by
  the student import (re-checked on confirm) and "Add Student". The setup checklist shows the count, the cap, and a
  warning from 90%, and has an optional "Login invitations" step.
- 10 tests in `invitations/tests/test_invitations.py` and one in `colleges/tests/test_onboarding.py` (checks 1-8); 16 rules
  broken on purpose and each was caught (one only after a test was tightened: failed attempts must not count towards 5).
  Checked in a browser on the demo college: the page, sending with no background worker, the e-mail in the console, its
  link opening the set-password page, the setup checklist count.

Before going live: a transactional mail service with SPF and DKIM on our sending domain, and one real invitation received
in Gmail and Outlook (spam folder check).
