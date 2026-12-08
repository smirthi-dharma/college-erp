# College ERP — Project Context

## What we're building
A multi-tenant cloud ERP for Indian colleges and universities, sold as a per-student annual subscription.
One platform serves every college; each college's data lives in its own PostgreSQL schema.
Positioning: "the ERP that gets your college accreditation-ready while running daily operations."

Full proposal (modules, roadmap, pricing, risks): kept outside the repository.

## Starting point
- Base: fork of Ansarimajid/College-ERP (Django, MIT licence), copied into this private repo.
- Keep `THIRD_PARTY_LICENSES.md` (the original MIT notice). Never copy GPL code from other projects.
- Treat the base as a scaffold: add tests and refactor each module as we touch it.

## Tech stack
- Backend: Django (server-rendered templates, no REST API for the pilot), Celery + Redis for background jobs
- Multi-tenancy: django-tenants, schema per college, subdomain per college (college.ourerp.in)
- Database: Supabase Pro (Mumbai region), used as plain PostgreSQL
- File storage: Supabase Storage; nightly DB dump copied to Cloudflare R2
- Frontend (decided 2026-11-19): the pilot ships as server-rendered Django templates plus a PWA (web app manifest and service worker, installable, works on a cheap Android phone). The Play Store comes later through a Trusted Web Activity wrapping the same site. No React, no Tailwind build, no Django REST Framework, no Capacitor for the pilot. Revisit only if a customer needs something the PWA cannot do. The manifest and service worker are NOT built yet.
- Hosting: Hostinger VPS (Mumbai) running the app via Coolify; Cloudflare free plan for DNS/HTTPS
- Integrations: Razorpay (fees settle to the college's own account), WhatsApp Cloud API (Meta, direct). No push notifications for the pilot: WhatsApp covers parent alerts (Firebase push was removed 2026-11-12).
- Developer machine: Windows + PowerShell

## Pilot MVP scope (Phase 1, target Jan–Apr 2027)
1. Institution setup: departments, programmes, batches/sections, subjects, regulations
2. Bulk Excel import of students, parents, staff
3. Student 360 profile
4. Fast teacher-marked attendance (phone-first, everyone present by default, tap absentees) with 75% shortage early warning. QR/geofence dropped 2026-11-09: screenshots can be shared and GPS faked; see docs/ATTENDANCE_ACCEPTANCE.md
5. Internal marks with auto CO-PO attainment (questions tagged with CO + Bloom's level)
6. Fees: structures, concessions, Razorpay/UPI payments, auto receipts, reminders
7. WhatsApp parent alerts (daily absence digest, fee due, marks)
8. Principal dashboard

NOT in the pilot: exams/results, timetable, admissions, library, hostel, HR/payroll, LMS.

## Roles
Super admin, Management/Principal, IQAC coordinator, HoD, Faculty, Office staff
(admissions, exam cell, accounts), Student, Parent, Placement officer.

## Non-negotiables
- Tenant isolation: College A must never see College B's data. Write tests for this first.
- Role-based access on every endpoint; audit log of every data change.
- Automated daily off-server backups; test a restore monthly.
- DPDP Act readiness: consent records, data export/deletion, India data residency.
- University rules (grading, CBCS, internal marks) stored as configuration, never hard-coded.
- Attendance must take under 30 seconds per class on a cheap Android phone.

## How we work
- One feature at a time, with acceptance checks agreed before building.
- Build in a branch with tests -> Smirthi tests locally as each role -> merge -> deploy to staging.
- Update the "Current status" section below at the end of each session.

## Current status
Demo data: `manage.py seed_demo [--schema demo]` (after `create_demo_college`) adds a programme, section, 2 subjects, 10 students with 9 guardians (mixed WhatsApp consent, two siblings), enrolments, 10 days of attendance, fees, and CO-PO data (5 COs, a CO-PO map, one locked internal test with marks); idempotent, demo schemas only (name must start with `demo`), never overwrites edits.

Last updated: 2026-12-08 (session 10: login invitations, plan and student cap on `feat/login-invitations`, stacked on DPDP: imported people get an e-mail with a set-password link, "Forgot your password?" works for them, e-mail settings from env, student cap enforced on import and Add Student; `docs/INVITATIONS_ACCEPTANCE.md`; 813 tests. Before it, DPDP data requests on `feat/dpdp-requests`, stacked on onboarding: public privacy notice per college, requests with 30-day answer dates, Excel copy of a student's data, erasure by anonymisation with blockers; `docs/DPDP_ACCEPTANCE.md`; 802 tests). Session 9 (2026-12-01: CO-PO attainment part 1 (#43) and college onboarding on `feat/college-onboarding` (platform admin page, set-password link, pause/resume, setup checklist; `docs/ONBOARDING_ACCEPTANCE.md`). Stacked: #37, #38, #39, #40, #41, #42, #43, then onboarding; merge in that order. 791 tests on the top of the stack). Session 8 (2026-11-30): project notes moved here (PR #37); fees acceptance checks and the sell-ready roadmap (`docs/SELL_READY_ROADMAP.md`); fees part 1 (#39), part 2 (#40), WhatsApp fee reminders (#41), opening balances (#42).

### Pre-sale cleanup (2026-11-19), stacked PRs, merge in order
- #24 `chore/remove-legacy`: leave, feedback, in-app notifications, Firebase push, the dead `erpnext_*` and old home templates, `preview.html`, `upload.html` are gone (migration 0015 drops six tables and `fcm_token`). Tests keep the old URLs at 404 for every role and every menu free of links to them.
- #25 `test/legacy-view-coverage`: tests for the admin, teacher, student and login pages: `hod_views` 34% to 98%, `staff_views` and `student_views` 100%. Two real bugs found and fixed (editing a person required re-uploading their picture; deleting a teacher who still teaches crashed).
- #26 `perf/query-counts`: attendance submit for 150 students 644 to 52 queries (about 20 of the code's own, the same for any class size) through `audit_trail.bulk.bulk_create_audited`, which still writes every audit entry; admin home page no longer loops per student; query-count tests; the no-bulk-writes scan now covers the whole project.
- #27 `feat/private-photos-csp`: pictures only through `/photo/<id>/` (role- and college-checked, 404 otherwise, JPEG/PNG/WebP up to 2 MB), no public `/media/`; Content-Security-Policy and Permissions-Policy on every response (`CSP_REPORT_ONLY=1` for staging). CSP still allows `'unsafe-inline'` scripts until the 20 templates with inline scripts are moved to files and a nonce is used. Checked in a real browser (DOM and console, not screenshots).
- PWA (branch `feat/pwa`, `docs/PWA_ACCEPTANCE.md`): manifest per college, service worker (keeps only the offline page and public static files, never a page or data), offline page, install bar, icons; 22 tests incl. the worker run in Node, mutation-checked; checked by hand in real desktop Chrome. **Not yet tested on a real Android phone** (checklist in the doc) and no offline attendance marking.
- Principal dashboard (branch `feat/principal-dashboard`): role "5" Management / Principal (read-only: every page outside a short list is 403, proved by a walk of every URL), `/dashboard/` tiles with fixed query count, `/dashboard/export/` Excel with an audit entry per download, `/management/users/` for the college admin, Student 360 for Management with the access log, shortage report open to Management and filterable by term. Demo login `principal@demo.in`.
- Still to do from this round: nightly pg_dump to Cloudflare R2 with a restore script and monthly restore test, Sentry, `/healthz` (prepared, not live); principal dashboard acceptance checks for approval; the PWA manifest and service worker.
- Never commit `.coverage` (now ignored). No tool or assistant attribution in commits, PR text, code or docs.

### Hardening week (2026-11-11), merged on 2026-11-11 except the staging branch
- `feat/consent-evidence`: every consent decision is an append-only `ConsentRecord` (who, when, how: paper form / verbal / parent self-service / system STOP; optional scan of the signed form, PDF/PNG/JPEG up to 5 MB, private download for the college admin only). Staff cannot claim "parent self-service".
- `feat/key-rotation`: `FIELD_ENCRYPTION_KEYS` (comma list, newest first, MultiFernet), `rotate_encryption_keys [--check]`, `new_encryption_key`, `docs/KEY_MANAGEMENT.md` (includes how to back the key up).
- `chore/staging-workers` (stacked on PR #13, merge #13 first): `docker-compose.yml` with web, Celery worker, Celery beat (exactly one), private Redis; only web migrates; static tests guard the files; `docs/STAGING_SETUP.md` updated. Never built or run (no Docker here, no staging yet).
- `feat/retention-resend`: message log kept 12 months (setting 1-60, nightly 03:30 IST task, `purge_message_log`), audited admin "Send again" for unclear messages (warning, max 3, within 7 days).
- `docs/demo-script`: `docs/DEMO_SCRIPT.md`, the 10-minute principal click path, run end to end on seed_demo data.

### Pilot items at a glance (checked 2026-11-10, after PR #8)
| # | Item | State | Notes |
|---|---|---|---|
| 1 | Institution setup | **Built** | Department, Programme, Regulation, Batch/Section, Subject, Term, Offering, Enrolment; `/structure/`. Not built: HoD-only-own-department rule (role "4" has no pages). |
| 2 | Bulk Excel import | **Built** | Students, parents, staff; preview, rollback, 2,000 rows max. Follow-ups: background processing, set-password e-mails, fees rollback blocker. |
| 3 | Student 360 | **Built** | Read-only page and list, role-filtered, alerts, access log. Refused attempts are logged. Not built: photo, documents, fees card content, CO-PO. |
| 4 | Attendance + 75% warning | **Built** | All five approved additions exist and are tested: per-subject vs overall setting (A1), condonation band and record (A2), teacher on-duty review (A3), retry-safe submit (A4), one-class substitutes (A5). Not built: timetable/holidays, offline marking, real-phone timing. |
| 5 | Internal marks + CO-PO | **Part 1 built** (branch `feat/co-po-attainment`, `docs/CO_PO_ACCEPTANCE.md`) | NBA PO sets (GAPC 4.0/3.0), PSOs, COs with Bloom level, CO-PO matrix, versioned attainment rule per regulation, assessments with question-wise marks and CO shares, lock + admin change with reason, CO levels, course and batch PO attainment, Excel, snapshots. Open questions answered with common-practice defaults (all settings): IQAC must confirm. Not built: university exam (SEE), rubrics, surveys (indirect), marks Excel import, NBA SAR table layout, NAAC export. |
| 6 | Fees + Razorpay | **Part 1 built** (branch `feat/fees-core`, `docs/FEES_ACCEPTANCE.md`) | Accounts role, heads, structures, charges, concessions (admin approves), late fines and waivers, counter payments (cash, cheque, DD, bank, UPI QR), gapless receipts per financial year, cancel/bounce by reversal, append-only ledger, dues and day-end reports, student's own fees page. **Part 2 built** (`feat/fees-online`): Razorpay with each college's own keys (`RAZORPAY_MODE`), Checkout, webhook, parent payment links, refunds, reconciliation, dashboard tile, Student 360 card, demo data. **Opening-balance import built** (`feat/opening-balances`). Not done: a real Razorpay test-mode payment (needs test keys). |
| 7 | WhatsApp parent alerts | **Partly built** | Absence digest BUILT (branch `feat/whatsapp-digest`, `docs/WHATSAPP_DIGEST_ACCEPTANCE.md`): template-only sender, one message per guardian per day, Celery job, dry run, retries, delivery webhook, daily report, usage and cost, consent screen, STOP opt-out. NOT done: manual run on Meta's test number, Tamil wording review. **Fee reminders BUILT** (branch `feat/whatsapp-fee-reminders`, `docs/FEE_REMINDERS_ACCEPTANCE.md`): off and dry run by default; 3 days before, then every 7 days overdue (at most 4); one message per guardian; payment link when online payment is set up; their templates still need Meta approval. Marks alerts not started. |
| 8 | Principal dashboard | **Built** (branch `feat/principal-dashboard`, `docs/PRINCIPAL_DASHBOARD_ACCEPTANCE.md`) | Read-only Management / Principal role (many users, made by the college admin), five tiles (attendance today, shortage, sections not marked, parent consent, fees placeholder), term picker, Excel (audited) and print, full Student 360 read-only with access log. 3,005 students render in about 0.1 s. Not done: eyes-on print on paper, a real principal confirming the tiles, "no classes today" switch. |

Non-negotiables still open: automated off-server backups and monthly restore test, DPDP parent logins and retention-based deletion (export, requests and erasure built 2026-12-08), real staging (none yet), phone timing of attendance.

- [x] Base repo running locally (Django 5.2.19 LTS, Python 3.13 in `.venv`, PostgreSQL 17 via Postgres.app, dev DB `college_erp_dev`). Config only from env / git-ignored `.env` (template `.env.example`). History reset to a clean orphan `main`; the old upstream history lives only in the local branch `legacy-upstream-history-LOCAL-ONLY` (contains upstream's secrets, NEVER push). Private repo `github.com/smirthi-dharma/college-erp`; CI (tests, ruff+bandit, pip-audit, check --deploy, secret scan) is green. **Workflow now: one branch + PR per feature, never commit straight to main; merge when CI is green.** Merged: PR #1 (project notes, docs/OBE_REFERENCE.md, docs/obe_seed.json), PR #2 (library models dropped, migration 0004).
- [x] Gap list: base vs pilot scope -> `docs/GAP_LIST.md`. The `user_type` string-vs-int bug is FIXED (with tests); remaining known crashes are only the out-of-scope library pages.
- [x] CI added in `.github/workflows/ci.yml` (tests on Postgres 17, ruff, bandit, pip-audit, `check --deploy` with production-like settings). All steps pass locally; first GitHub run passed (2026-11-09).
- [x] Security audit of every inherited view -> `docs/SECURITY_AUDIT.md` (15 findings fixed, 9 open items). Explicit `@role_required` / `@public_view` on every endpoint (deny by default), teacher object-level checks, CSRF everywhere, POST-only deletes/logout, stored XSS fixed, password validators on, inactive users blocked, secrets moved to env. Biggest open item: no login rate limit (add django-axes before pilot).
- [x] Audit log: new tenant app `audit_trail` (append-only, DB trigger, per college, PII masked). 18 tests.
- [x] Login lockout (django-axes 9): 5 failures per email+address = 30 min lock (429), per-college, audited. Library pages removed from URLs/menus/views (models remain). Secret scan: detect-secrets baseline is empty and runs in CI; Firebase config now from `FIREBASE_WEB_CONFIG`; upstream README/CONTRIBUTING/SECURITY/CODE_OF_CONDUCT (another person's email, demo credentials) replaced by our own README.
- 84 tests total (`manage.py test`): 17 tenant isolation, 49 main_app, 18 audit. Each new view needs a role decorator; new apps with models must be added to `AUDIT_APPS`.
- [x] Admin lockdown + 2FA (branch `feat/admin-2fa`, acceptance 19-21 of the academics checklist): Django admin moved to `/platform-admin/`, only superusers listed in `PLATFORM_ADMIN_EMAILS` with a TOTP code (django-otp); college users never get in; admin edits/deletes are audited with the admin as actor (tested); `manage.py create_platform_admin <schema> <email> [--reset-2fa]`. Also fixed the CustomUser admin page (it crashed). Not yet: recovery codes; academics models are registered in the admin.
- [x] Pilot item 1, institution structure (branch `feat/academics-models`): new tenant app `academics` (Department, Programme, Regulation, Batch, Section, Subject, AcademicTerm, SubjectOffering, Enrolment) replaces Course/Session/Subject everywhere; legacy data migrated (main_app 0005-0007, tested). Enrolment rules: core offerings auto-enrol the section; electives by HoD or Excel (.xlsx, column `email`); joining/moving section auto-enrols into core offerings and withdraws from the old ones without deleting marks/attendance; outside-section (arrear) enrolment allowed; every change audited. HoD pages under `/structure/`. Acceptance checks: `docs/ACADEMICS_ACCEPTANCE.md` (items 1-18 built; 19-21 = admin lockdown + 2FA + admin audit test = next branch `feat/admin-2fa`, NOT built). 118 tests. Not built yet: roll numbers, HoD-only-own-department rule, Excel bulk import of students/staff (feature 2). Each new view needs a role decorator; new apps with models must be added to `AUDIT_APPS`.
- [x] Role rename (branch `chore/rename-college-admin-role`): role "1" is now `COLLEGE_ADMIN` / label "College admin" (stored value unchanged, state-only migration 0008); URL-policy test now walks every application URL and pins the public pages. A scoped Head-of-department role ("4") is added with the bulk-import feature.
- [x] Pilot item 2, bulk Excel import (branch `feat/bulk-import`, acceptance `docs/BULK_IMPORT_ACCEPTANCE.md`): students, parents, staff from `.xlsx` at `/import/` (college admin only, 403 for others); validate -> preview -> confirm, all-or-nothing, 2,000 rows max, no passwords, free-text roll numbers unique ignoring case, guardians shared between siblings, `whatsapp_consent` default unknown with a single guarded sender (`main_app/whatsapp.py`), rollback of an import while unreferenced, SHA-256 of each file. New fields: roll number, date of birth, phone, employee ID. New role "4" Head of department (no pages yet). 216 tests. Follow-ups: background processing for bigger files, set-password e-mails, fees rollback blocker, consent recording.
- [x] Pilot item 7a, WhatsApp absence digest (branch `feat/whatsapp-digest`): new tenant app `messaging` (DigestSettings off+dry-run by default, DigestRun/DigestMessage with unique per guardian-day, append-only DeliveryEvent, UsageRate, encrypted CollegeSecret), `main_app/whatsapp.py` now template-only (`send_template`, no free text), Celery tasks + `manage.py run_digest`, public-schema `colleges.MessageRoute` routes Meta's webhook to the right college, signature-checked, `/messaging/` admin pages. `Guardian` gained preferred_language and consent record fields. Celery, redis, cryptography added. 370 tests. Needs env vars listed in the acceptance doc.
- [x] Pilot item 4, teacher-marked attendance + shortage warning (branch `feat/fast-attendance`, `docs/ATTENDANCE_ACCEPTANCE.md`; QR dropped): phone-first `/attendance/` (everyone present, tap absentees, one submit, retry-safe), statuses present/absent/on-duty (teacher on-duty flagged for college-admin review), per-Regulation `AttendanceRule` (75% required / 80% warning / 65% condonable, per-subject or overall basis, 3-day teacher edit window; to confirm with faculty), Condonation records, one-class substitutes (only the substitute marks that class), shortage report + Excel, student page and banner. 270+ tests. Not built: WhatsApp digest (item 7, uses `shortage_students()`), timetable/holidays, offline marking.
- [x] Pilot item 3, Student 360 (branch `feat/student-360`, `docs/STUDENT360_ACCEPTANCE.md`): read-only `/students/` (search, filters, 50 per page, attendance badge) and `/students/<id>/`, student's own `/students/me/`. College admin sees everything; teacher only students actively enrolled in their offerings, without date of birth, address, guardian phones, consent or recent changes, and marks only for their own subjects; student only their own page; HoD 403. Alerts (shortage/warning, on-duty pending, no consent, no guardian, no section), fees placeholder, recent audit entries (admin). New tenant app `student360` with append-only `StudentAccessLog` (who viewed whom; refused attempts are logged too, with outcome `refused`). Fixed: 0.00% attendance rendered as "-". Not built: editing, photo, documents, fees, CO-PO, print.
- [x] Multi-tenant setup with django-tenants 4.0.1: `colleges` app (College + Domain), schema per college, subdomain routing, per-college media paths. 17 isolation tests in `colleges/tests/` pass (run `manage.py test colleges`); mutation-checked (they fail if sessions go to the public schema or media storage is shared). Setup steps in `docs/DEV_SETUP.md`; demo college via `manage.py create_demo_college` (http://demo.localhost:8000). Follow-ups in `docs/GAP_LIST.md` ("Tenancy follow-ups"): super-admin/public site, serving uploaded media per college, tests for Celery/cache/backups once those exist.
- [~] OBE / CO-PO data model: official rules now in `docs/OBE_REFERENCE.md` + `docs/obe_seed.json` (versioned PO sets, rubric support, configurable targets); design drafted in `docs/CO_PO_DATA_MODEL.md` (models, calculation with a golden example, rules-as-config, roles, 10 acceptance checks, 5 open questions). Nothing built. Waiting on Smirthi to approve the acceptance checks and answer the open questions (accreditation target, default thresholds, internal-only attainment, question-wise marks, audit-log timing). Needs `academics` minimum models (pilot item 1) before `obe` can be built; the audit log now exists. NOT started: Smirthi is confirming the open questions with faculty.

Housekeeping done: merge conflict fixed, secrets/DEBUG/ALLOWED_HOSTS/reCAPTCHA/FCM keys moved to env vars, initial migrations added, `db.sqlite3` untracked, `THIRD_PARTY_LICENSES.md` added. Old secrets still exist in git history (they belong to the upstream author). Env vars: see `docs/DEV_SETUP.md`.
