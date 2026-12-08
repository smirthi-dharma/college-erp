# Privacy request register: acceptance checks

Status: implemented as an initial college request register. This PR does not claim legal compliance and does not automatically export, correct, or erase student or guardian records. The college reviews each request and decides what action is appropriate.

## Scope

- Students can submit and view their own access, correction/update, erasure, and grievance requests.
- A college admin can record requests received from a student or guardian by email, phone, or in person, and can review all requests in that college.
- Each case records the linked student or guardian, request type, intake channel, identity-check status, workflow status, response, and admin-only notes.
- Only a college admin can change identity or workflow status. Closing a case as completed or declined requires a response visible to the requester.
- Every create and change is written to the tenant's append-only audit log. Request details and notes are masked in that log.
- Students see only requests linked to their own student record. Teachers and Management have no access. A guardian has no login yet; college admins record a guardian request after receiving it through an existing contact channel.
- There is no delete action for request records. Removing a linked student or guardian leaves the case record in place with its subject link cleared.

## Follow-up work

- Generate a portable data export and attach it to an access request through a private, authenticated download.
- Add a correction workflow that records the requested change and the outcome.
- Add a controlled erasure/anonymisation process that checks educational, financial, and other retention requirements before changing records. No automatic deletion should be added until those retention rules are agreed with the college.
- Add a configurable college privacy contact and public notice, plus a parent/guardian submission path with identity verification.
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
