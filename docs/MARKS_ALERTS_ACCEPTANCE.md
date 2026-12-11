# Pilot item 7c: WhatsApp marks alerts to parents. Acceptance checks

**Status: APPROVED 2026-12-11 with the defaults below** (go-ahead: "WhatsApp marks alerts").
Roadmap Tier B item 7 (`docs/SELL_READY_ROADMAP.md`). Builds on the absence digest (`docs/WHATSAPP_DIGEST_ACCEPTANCE.md`), fee
reminders (`docs/FEE_REMINDERS_ACCEPTANCE.md`) and internal assessments (`docs/CO_PO_ACCEPTANCE.md`).

## What it is

When a teacher locks an internal assessment (test, assignment, quiz, lab), its marks are final. That evening each parent who
said yes to WhatsApp gets one message with their children's new marks: subject, assessment and "34 / 50" (or "absent"). If the
college admin later corrects a locked mark, the parent gets the new total once, marked "corrected".

## Decisions (defaults)

| # | Question | Default |
|---|---|---|
| M1 | On by default? | **No.** Off and in dry run until the college admin turns it on: its own switch, apart from the digest and fee reminders. |
| M2 | Which marks | Internal assessments that are **locked** (locking is how a teacher says "final"). Open (unlocked) assessments are never sent. Only assessments locked, or corrected by the admin, in the **last 3 days** (a setting, 1-14), so switching alerts on does not send a term's old marks. |
| M3 | When | Once a day at **18:00** India time (a setting): everything locked since the last run goes in one message per guardian. |
| M4 | Who | Guardians with WhatsApp consent "yes" (primary guardian only if the digest setting says so); inactive students left out. **One message per guardian per day**: several children and several assessments are combined. |
| M5 | What it says | Template `marks_alert` (English and Tamil), 3 variables: guardian's name; for each child "Name: Maths (MA101) Internal test 1 34 / 50; Physics (PH101) Quiz 2 absent"; the college name. Long lists end with "and N more, please contact the college". Draft text below; Tamil needs a native speaker, and Meta must approve both (category "utility"). |
| M6 | The number | Total of the question marks out of the assessment's maximum. "absent" when absent for every question; absent for some questions counts 0 for those. A student with no mark entered at all is left out of that assessment (not "0"). |
| M7 | Told once | Each child's mark for an assessment is sent once. If the admin changes a locked mark afterwards (with a reason, as today), the new total is sent once as "(corrected)". Unlocking and locking again with the same total sends nothing. A dry run never counts as told. |
| M8 | No consent today | If a guardian had no consent when the marks were sent, nothing is recorded as told, so they get those marks if they say yes within the 3 days. |
| M9 | Everything else | Exactly as the digest: consent re-read just before sending, STOP opts out, never two messages of this kind to a guardian on one day, retries for safe errors, "unclear" not retried by itself (the admin may send again), delivery reports, daily report, usage, 12-month retention. |

Draft English body (`{1}`..`{3}` are the variables):
> `marks_alert`: Dear {1}, new internal marks: {2}. For any query please contact the college. - {3}

## Acceptance checks

**Safety (first)**
1. A guardian without consent "yes" never gets marks; consent withdrawn after the list is built still stops the message.
2. College B's run never reads or messages College A's guardians or marks.
3. Off and in dry run by default; a dry run sends nothing and does not count as "told" (the live run later still sends).
4. Never twice: running the same day again (or from two workers) adds no second message; the next day does not repeat marks
   already sent.
5. An open (not locked) assessment is never sent; an assessment locked more than 3 days ago is not sent when alerts are switched on.

**Content**
6. Golden example: stud1 has 6 + 7.5 of 10 + 10 on a locked "Internal 1" of Maths: the message says
   "Stu One: Maths (MA101) Internal 1 13.5 / 20". Absent for both questions: "absent". No mark entered: not listed.
7. Two children of one guardian, and two assessments of one child, are one message. Only the approved `marks_alert`
   template is used, in the guardian's language; variables have no line breaks and fit 1024 characters.

**Corrections**
8. The admin changes a mark of a locked assessment after the alert: the next run sends "… 15.5 / 20 (corrected)" once.
   Unlock and lock again without changing marks: nothing is sent.

**Reports and settings**
9. The daily report, CSV, usage and retention include marks alerts, marked as such; students whose guardian could not be told
   are counted.
10. Only the college admin changes the settings (403 for everyone else); changes are audited.

## Not in this item
University exam results, marks alerts by SMS or e-mail, per-subject opt-out for parents, the class average in the message.

## As built (2026-12-11, branch `feat/whatsapp-marks-alerts`)

- Marks alerts are a third `kind` (`marks_alert`) on the digest's runs and messages, so they share the consent check, dry run,
  never-twice keys, retries, delivery reports, report page and CSV, usage, retention and "send again". Their own switch, dry
  run, time (18:00) and look-back (3 days) are on the WhatsApp settings page.
- `messaging/marks.py` works out what each child's guardian should hear: locked assessments that were locked, or corrected by
  the admin (a `MarkChange`), inside the look-back; the total out of the maximum, "absent", or nothing when no mark was entered;
  only marks that differ from what the parent was last told (a correction says "(corrected)").
- `MarksNotice` records, per message, child and assessment, the total that was said. Written only when the message is to be
  sent or shown in a dry run, so a parent without consent today is told once they say yes within the look-back. Dry-run notices
  never count for the live run. They go with their message (retention) and with the child (DPDP erasure).
- One child with many assessments is cut into whole items with "and N more, please contact the college" (found by the 1024
  character test: it used to be cut mid-word).
- Celery dispatcher (every minute) and `manage.py run_digest --kind marks_alert`.
- 13 tests in `messaging/tests/test_marks_alerts.py` (checks 1-10, erasure, inactive students); 837 tests in all.
  15 rules broken on purpose, each caught (three only after a test was sharpened; one redundant check
  was removed instead). Checked on the demo college in a dry run: siblings in one message, decimals as entered, guardians
  without consent skipped, nothing sent.

Before going live: submit `marks_alert_en` and `marks_alert_ta` (category utility) to Meta and wait for approval; a native
speaker checks the Tamil; one run on Meta's test number.
