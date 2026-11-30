# Pilot item 7b: WhatsApp fee reminders. Acceptance checks

**Status: DRAFT 1, 2026-11-30, built on the proposed defaults below** (you chose "WhatsApp fee reminders" as the next build).
Every decision is a setting or a small change; say which to change. Builds on the absence digest
(`docs/WHATSAPP_DIGEST_ACCEPTANCE.md`) and on fees (`docs/FEES_ACCEPTANCE.md`).

## What it is

Before an instalment falls due, and a few times after it is overdue, each parent who said yes to WhatsApp gets one message
listing what their children owe, with a one-time payment link when the college takes online payments. It stops by itself
once the fees are paid, because every day's list is worked out from the live dues.

## Decisions (proposed defaults)

| # | Question | Proposed |
|---|---|---|
| F1 | On by default? | **No.** Off, and in dry run, until the college admin turns it on (its own switch, separate from the absence digest). |
| F2 | When | **3 days before** the due date, then on the **1st day overdue** and **every 7 days** after, **at most 4** overdue reminders (days 1, 8, 15, 22). All three numbers are settings (days before 0-30, 0 = none; every 1-30 days; at most 0-10). |
| F3 | What time | **10:00** India time (a setting). |
| F4 | Who | Guardians with WhatsApp consent "yes", primary guardian only if the digest's setting says so. **One message per guardian per day**: brothers and sisters are combined. Inactive students are left out. |
| F5 | What it says | Template `fee_reminder` (English and Tamil), 3 variables: guardian's name; for each child "Name: Rs amount due on date" plus a payment link; the college name. Draft text below; Tamil needs a native speaker's review, and both must be approved by Meta (category "utility") before going live. |
| F6 | Payment link | Only when the college has Razorpay set up and parent links switched on: a new one-time 7-day link per child, in that message only. A dry run creates **no** link (it shows `[payment link]`). |
| F7 | Amount | The instalment's amount due on the day, late fine included. A child whose instalment is paid (or who owes nothing) is not mentioned; a guardian with nothing to say gets nothing. |
| F8 | Everything else | Exactly as the absence digest: consent re-read just before sending, STOP opts out, never sent twice, retries for safe errors, "unclear" never retried by itself (the admin may send again), delivery reports, daily report, usage and cost, 12-month retention. |

Draft English bodies (`{1}`..`{3}` are the variables). Two templates, so a message never mentions a link it does not have:
> `fee_reminder`: Dear {1}, college fees are due: {2}. Please pay online using the link, or at the college office. - {3}

> `fee_reminder_office` (no online payment): Dear {1}, college fees are due: {2}. Please pay at the college office. - {3}

## Acceptance checks

**Safety (first)**
1. A guardian without consent "yes" never gets a reminder; withdrawing consent after the list is built still stops it.
2. College B's reminder run never reads or messages College A's guardians or dues (two colleges, different data).
3. Off by default and in dry run by default; a dry run sends nothing and creates no payment link.
4. Never twice: running the same day again (or from two workers) creates no second message for a guardian; the absence
   digest and the fee reminder to the same guardian on the same day are two different messages, each sent once.

**Who and when**
5. Golden example: instalment due on day D. A reminder goes on D-3, D+1, D+8, D+15, D+22; none on D-2, D, D+2, D+29.
   Changing the three settings changes the days.
6. Paid in full before a reminder day: no reminder. Part paid: the reminder shows what is still due, fine included.
7. Two children of one guardian, both due: one message listing both. Only one due: only that one is listed.
8. Students with dues but no (primary) guardian are counted as "could not be told" on the report.

**Content**
9. The message lists name, amount and due date per child; with Razorpay set up and links on, each child has its own working
   `/pay/<token>/` link (valid 7 days, for that child only); without, no link. Variables have no line breaks and fit
   WhatsApp's 1024-character limit (long lists end with "and N more").
10. Only the approved `fee_reminder` / `fee_reminder_office` templates can be sent (no free text), in the guardian's language or
    the default; a message without a link never says "using the link".

**Reports and settings**
11. The daily report, CSV, usage and retention include fee reminders, marked as such.
12. Only the college admin can change the settings (403 for everyone else); changes are audited.

## As built (2026-11-30, branch `feat/whatsapp-fee-reminders`)

The absence digest's machinery now carries a `kind` (absence digest or fee reminder) on its runs and messages, and the
unique keys include it, so fee reminders get the same consent check, dry run, never-twice, retries, delivery reports,
report page, usage, retention and "send again". `fees/reminders.py` decides who is due a reminder on a day; the Celery
dispatcher (every minute) and `manage.py run_digest --kind fee_reminder` start the run. A reminder's payment link asks for the
amount the message names (that instalment and its fine), not everything owed. 15 tests in `fees/tests/test_reminders.py`
(checks 1-12); five rules were broken on purpose and each was caught. Checked on the demo college in a dry run: brothers
and sisters in one message, the concession reflected, unconsented guardians skipped, the student without a guardian counted.

Before going live: submit the four templates (`fee_reminder_en/_ta`, `fee_reminder_office_en/_ta`, category utility) to
Meta and wait for approval; have a native speaker check the Tamil; run once on Meta's test number.

## Not in this item
Marks alerts; reminders by SMS or e-mail; per-programme schedules.
