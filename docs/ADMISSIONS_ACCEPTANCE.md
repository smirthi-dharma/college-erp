# Admissions intake and enrollment

This feature is a college-admin workflow outside the pilot MVP. It provides an internal application register, document review, offer decisions, and conversion of an accepted applicant into the existing student model.

## Workflow

1. A college admin creates an admission cycle for a programme with an opening date, closing date, and open/closed switch.
2. The admin records an applicant. An email address can appear only once in the same cycle; the same person can apply in a later cycle.
3. The admin reviews the record and any uploaded documents. A replacement request requires a note; reviewed files remain attached to the application history.
4. Status changes follow the allowed path: submitted → under review → offer made → offer accepted → enrolled. A candidate can also be waitlisted, not admitted, or withdraw. Enrollment is a separate action from accepting an offer.
5. Enrollment requires a section in the applied programme and an unused roll number. It creates a student account with a random undisclosed password, assigns the section, and links the student to the application. Existing core-offering enrollment rules run when the student profile is saved.

## Privacy and access

- Every page is college-admin-only. Admissions office roles and the public applicant portal are later work because the current role model cannot scope admissions access to office staff.
- Uploaded PDFs and images are limited to 5 MB, stored under random tenant-specific names, and downloaded only by a college admin as attachments. They are never served from a public media URL.
- Audit logging records workflow changes while masking applicant details, notes, and file paths.
- Student accounts receive an undisclosed random password. The student can set a password through the existing reset flow after college email delivery is configured; the password is never shown to staff.
- A future PR can add public application submission, applicant email verification, admissions-office permissions, and automated setup invitations.

## Acceptance checks

- A cycle rejects a closing date before its opening date and duplicate programme/name pairs.
- A duplicate applicant email in one cycle is rejected case-insensitively.
- Search and filters do not expose applications to staff, students, or anonymous users.
- Status changes outside the configured transition map are rejected; only POST actions change state.
- Uploads reject unsupported, oversized, and content-mismatched files. A document can be reviewed once; a replacement is a new file and requires a note when rejected.
- Document downloads require the college-admin role, use attachment disposition, and return private/no-store headers.
- Enrollment refuses a different programme, reused roll number, duplicate account email, or application that has not reached offer accepted.
- A successful enrollment links the created student, sets the section and roll number, and leaves the application and student changes in the audit log.
- Every model remains tenant-scoped; uploaded file paths include the tenant schema through the configured tenant storage backend.
