# Privacy request register: acceptance checks

Status: implemented in phases. The request register records access, correction, erasure, and grievance cases. A verified student access case can generate the bounded JSON export described below. This workflow does not claim legal compliance and does not automatically correct or erase student or guardian records.

## Scope

- Students can submit and view their own access, correction/update, erasure, and grievance requests.
- A college admin can record requests received from a student or guardian by email, phone, or in person, and can review all requests in that college.
- Each case records the linked student or guardian, request type, intake channel, identity-check status, workflow status, response, and admin-only notes.
- Only a college admin can change identity or workflow status. Closing a case as completed or declined requires a response visible to the requester.
- Every create and change is written to the tenant's append-only audit log. Request details and notes are masked in that log.
- Students see only requests linked to their own student record. Teachers and Management have no access. A guardian has no login yet; college admins record a guardian request after receiving it through an existing contact channel.
- There is no delete action for request records. Removing a linked student or guardian leaves the case record in place with its subject link cleared.
- A verified student access request can be downloaded as JSON by that student or a college admin. The file is generated in memory, is not stored by the application, and each generation records an immutable metadata-only export log with a SHA-256 digest.
- The current export includes the student's account/profile fields, academic placement, enrolment history, attendance, internal marks, and guardian relationship labels. It excludes guardian contact details/consent evidence, uploaded file contents, message-delivery content, audit-log entries, and other students' records.
- Export identity is checked by a college admin in the case workflow. Only the college admin and the student linked to the case can download it; teacher and Management roles are refused.
- Correction requests retain the requested change in the case details. After identity verification, a college admin records whether it was applied, the existing record was already correct, or it was not applied; a completed or declined case still needs a response visible to the requester. This records the decision and does not edit student, academic, attendance, fee, or guardian data.
- An erasure case cannot be closed until a college admin records the approved retention-schedule review and its basis. The record is masked in audit logs, visible only to college admins, and does not itself delete or anonymise records.
- Each college can publish its approved plain-text privacy notice and configure a privacy contact name, email, and phone in its own tenant. The public page is available without login; an unconfigured notice is shown as unpublished. The application does not draft legal notice text.

## Follow-up work

- Extend the export after the fee and OBE modules merge; review the included categories against the college's notices and retention schedule.
- Add a safe export path for guardian-only requests after guardians have an authenticated portal and identity-verification process.
- Define and review any later, field-specific correction execution workflow with the relevant data owners, including evidence and rollback requirements.
- Define the college-approved retention schedule and review it with the relevant data owners before implementing any actual erasure/anonymisation action. No automatic deletion should be added until those rules are agreed.
- Add a parent/guardian submission path with identity verification. Have the college's counsel review notice wording and data categories before relying on the public notice.
- Integrate exports and retention checks for fee and OBE records after their currently open PRs merge.
- Prepare a Data Processing Agreement with legal review.

## Legal source and timing

The Digital Personal Data Protection Act, 2023 and the Digital Personal Data Protection Rules, 2025 use phased commencement. The Gazette notification dated 13 November 2025 schedules sections 3–17 and most of section 27, plus Rule 14 (rights request means and grievance redressal), for eighteen months after publication (13 May 2027). Product wording, response targets, retention policies, and the college's controller/processor responsibilities must be reviewed with qualified counsel before relying on this workflow.

- [DPDP Act commencement notification, G.S.R. 843(E), 13 November 2025](https://egazette.gov.in/WriteReadData/2025/267647.pdf)
- [Digital Personal Data Protection Rules, 2025, G.S.R. 846(E), 13 November 2025](https://egazette.gov.in/WriteReadData/2025/267650.pdf)

## Checks

1. A student can submit a request, and the case is linked to that student's tenant record.
2. A student can list and read only their own cases; changing an ID in the URL does not expose another student's request.
3. A college admin can record a request for exactly one student or guardian, list all cases, and update review fields.
4. A completed or declined request cannot be saved without a response summary.
5. Teachers, Management, and anonymous users cannot read or modify the request register.
6. Case creation and review are audited; request detail fields are masked in the audit log.
7. Cross-college users cannot find or change another college's cases.
8. No request action directly deletes or changes academic, attendance, fee, or guardian records.
9. An unverified, declined, guardian-only, or unrelated student's case cannot generate an export.
10. A verified student access export contains only the linked student's bounded data scope, sets no-store headers, and writes an immutable metadata-only generation record without storing the JSON file.
11. A correction request cannot be closed without verified identity, a public response, and an outcome that matches its completed or declined status; saving the outcome does not change the underlying student records.
12. The privacy notice is readable without login on the tenant's domain, each college's settings are isolated to its schema, and the notice text and contact fields are masked in audit logs.
13. An erasure case cannot be closed without a completed retention review, a documented basis, verified identity, and a requester-visible response; the review path makes no data deletion or anonymisation.
