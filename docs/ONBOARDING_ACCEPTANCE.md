# College onboarding. Acceptance checks

**Status: APPROVED 2026-12-01 with the defaults below** (go-ahead: "Yes, onboarding next", after "dont ask me").
Roadmap Tier A (`docs/SELL_READY_ROADMAP.md`): a new college is set up from a page, not by running commands on the server.

## Decisions (defaults)

| # | Question | Default |
|---|---|---|
| N1 | Who onboards a college? | **Our platform admins only**: the existing `/platform-admin/` login (listed e-mail + password + authenticator code). Colleges never sign themselves up in the pilot. |
| N2 | What the form asks | College name, short code, first college admin's first name, last name and e-mail. |
| N3 | Web address | `<code>.<COLLEGE_BASE_DOMAIN>` (new setting; `localhost` in development, e.g. `ourerp.in` live). The code is 3-30 lowercase letters or digits, starts with a letter, and is not reserved (www, admin, api, mail, staging, public, ...). |
| N4 | First admin's password | **Never chosen or seen by us.** The result page shows a one-time "set your password" link (valid 3 days, works once) to send to the college; a new link can be made later from the colleges list. |
| N5 | Pause a college | A platform admin can pause and resume a college with a reason (e.g. unpaid subscription). While paused, every page of that college says it is paused (HTTP 503), but the signature-checked Razorpay and WhatsApp webhooks still work, so money and delivery reports are never lost. |
| N6 | Setup checklist | The college admin gets `/setup/`: the steps to go live, each ticked automatically from the data (structure, terms and offerings, staff, students, attendance rule, fees, online payment, WhatsApp, COs), with a link to the page that does it. The admin home page shows "x of y done" until all required steps are done. |
| N7 | Audit | Creating, pausing, resuming and making a new link are written to the college's own audit log with the platform admin's e-mail. |

## Acceptance checks
1. A platform admin with a valid authenticator code creates a college from the page: its schema, address and first admin
   exist, the result page shows the address and a set-password link, and the new college's login page works.
2. Without the authenticator step, or as any college user (even a college admin), the onboarding pages are refused.
3. Bad or reserved codes, a code or address already in use, and a bad e-mail are refused with a clear message and nothing
   is created.
4. The set-password link lets the first admin choose a password (the usual password rules apply) and log in; it works only
   once, is refused after 3 days or when altered, and does not exist for another college's user.
5. A paused college's pages answer "paused" (503) for everyone; its webhooks still reach their views; resuming restores
   access; other colleges are not affected.
6. The new college starts empty (no data from any other college) and has the NBA PO sets loaded.
7. The setup checklist ticks each step from the data and only the college admin can open it.
8. Every onboarding action is in the new college's audit log with the platform admin's e-mail.

## As built (2026-12-01, branch `feat/college-onboarding`)

- Platform admin pages, inside the 2FA admin: `/platform-admin/colleges/` (list, new set-password link, pause with a reason,
  resume) and `/platform-admin/colleges/onboard/`. Code in `colleges/onboarding.py` and `college_management_system/platform_views.py`;
  creating a college takes about 1-2 seconds on the dev database.
- `College` gained `paused_reason`, `paused_at`, `onboarded_by` (public migration `colleges 0003`); `PausedCollegeMiddleware`
  answers 503 for a paused college except its two webhooks, static files and the platform admin.
- `/set-password/<uid>/<token>/` (public, the token is the key; Django's password-reset token, 3 days, single use).
- `/setup/` checklist (`dashboard/setup.py`): 7 required and 6 optional steps; the admin home banner shows "x of 7" in one query.
- 8 tests in `colleges/tests/test_onboarding.py` (checks 1-8, including the full create -> set password -> log in path);
  nine rules broken on purpose and each was caught. Checked in a browser: setup checklist, home banner, broken link page.
  Not clicked through in a browser: the platform admin pages themselves (they need a real authenticator code; the tests walk
  the same login with a generated one).

## Not in this item
Self-service sign-up, billing and invoices, custom domains per college, deleting a college (kept a manual, two-person
operation), bulk e-mail of the set-password link, a public marketing site.
