# Project: AI-Based College Complaint Management System
Web platform where students and staff register complaints; AI classifies category, seriousness and priority; complaints are routed to the right authority; users track status, message, edit/withdraw, and authorities escalate. The system records/routes/tracks - it does NOT resolve issues.

## Roles
Student, Staff, Proctor (a Staff member with extra permissions, logs in with staff credentials), HOD, Principal, plus the AI module. No admin UI; accounts/roles/assignments are created by CLI import scripts.
- Exactly ONE active HOD per department (the HOD changes over time).
- Exactly ONE Principal for the whole college.
- Enforce both in the database AND the service layer.

## Source data and login
- Students have ONLY: usn, name. Staff have ONLY: pno, name. No email, phone, semester, designation exist. Do not add fields for them.
- Login ID: students use USN, staff/Proctor/HOD/Principal use PNO. login_id is a case-insensitive-normalised (uppercase), unique TEXT value. Never treat USN/PNO as numbers; preserve leading zeros.
- Department is NOT in the source files: it is supplied by an import flag (--department CODE) or an optional "department" CSV column. Every student and staff member must have a department; the Principal has none.
- Passwords are random, generated per user at account creation, hashed in the DB (bcrypt/argon2). Plaintext appears ONLY in the one-time generated credentials CSV/PDF, which is gitignored. Never log passwords.
- No email exists, so notifications are in-app only and password resets are done by CLI.

## Scale rule
Prototype data = one department, one semester, but NOTHING may be hardcoded to a single department. Departments, HOD mapping and proctors are data-driven.

## Complaint categories and routing
Student categories: ACADEMIC, DEPARTMENT, INFRASTRUCTURE, OTHER.
Staff categories: STUDENT_RELATED, DEPARTMENT, INFRASTRUCTURE, OTHER.
Routing:
- ACADEMIC (student) -> only the student's current Proctor (student cannot choose). If no current Proctor: block submission with a clear message.
- DEPARTMENT and INFRASTRUCTURE -> the HOD of the complainant's department.
- OTHER (everything not academic/department/infrastructure) -> the single Principal.
- STAFF STUDENT_RELATED (requires student USN) -> that student's current Proctor; fallback to the student's department HOD.
- If the target authority does not exist (no HOD for dept, no Principal): reject submission with a clear message. Never assign an arbitrary user.
- The user's selected category controls routing. The AI category is stored separately; if they differ set mismatch_flag=true and show it to authorities only. AI never changes routing.

## Access rule (security critical)
ALL complaint visibility goes through ONE function can_view_complaint(user, complaint) -> NONE|READ|HANDLE and ONE query filter visible_complaints_query(user). Never write ad-hoc access checks in routes.
- Student/Staff: only complaints they submitted.
- Proctor: complaints currently assigned to them (HANDLE); academic complaints of currently assigned students; read-only for complaints they escalated away.
- HOD: all complaints routed to their department's HOD position (current and historical, because the position, not the person, owns them) plus forwarded ones; read-only for ones they escalated away.
- Principal: ONLY complaints assigned or forwarded to the Principal. NEVER complaints held only by Proctors/HODs.
- A former HOD (demoted) loses all HOD access.
Unauthorized access returns the same 404 as a non-existent complaint.

## Status, withdrawal and priority
Statuses: Pending, In Progress, Resolved (only these three). New complaint = Pending. Only the currently assigned authority changes status; Resolved can be reopened (logged, note required).
Withdrawn is NOT a status: it is withdrawn_at/withdrawn_reason fields. Withdrawn complaints are closed, read-only, hidden from active inboxes (visible via a "Withdrawn" filter), excluded from priority reassessment, messaging disabled, history kept. Never hard-delete complaints.
Priority labels: Low, Medium, High, Critical. Keep ai_priority, initial_priority, current_priority, manual override fields, assessed_at. Periodic reassessment uses seriousness + elapsed time. Resolved and withdrawn complaints are never escalated. A new serious complaint can outrank an older minor one. AI failure => ai_status=failed, priority Medium, retried by scheduler.

## Edit / withdraw by complainant (students and staff)
- Allowed only until Resolved, only for the complainant's own complaint.
- Editable: title, description, images, and category (category ONLY while Pending; changing it re-routes the complaint and notifies old and new authority).
- Every edit stores a revision (complaint_revisions), notifies the current authority, re-runs AI and priority, never resets status or deletes messages. Use optimistic locking (version column).
- Withdrawn or Resolved complaints cannot be edited. A withdrawn complaint cannot be un-withdrawn (user files a new one).

## HOD / Principal changes
- change-hod: new HOD replaces old HOD in that department; old HOD becomes STAFF; all non-resolved complaints held by the old HOD are reassigned to the new HOD with a history entry; new HOD can see the department's complaint history.
- replace-principal: transfers the Principal role to another account; open complaints assigned to the Principal move to the new one.

## Escalation
Proctor -> HOD, HOD -> Principal. Reason mandatory. Immediate reassignment. Escalation(id, complaint_id, previous_authority_id, new_authority_id, reason, timestamp). Former authority keeps read-only access.

## Attachments
jpg/png/webp only, max 5 MB each, max 3 per complaint. Verify real file type, strip EXIF, random filenames. Serve only via an authorized endpoint.

## Messaging
Between the complainant and the current assigned authority; former authorities read-only.

## Security
Passwords hashed, never plain text. JWT auth. Role checks via dependencies. pydantic validation. No secrets in logs. CORS limited to frontend origin. An inactive account marker by itself must not block login.

## Engineering rules
- Business logic in app/services, not route handlers. Type hints, docstrings on services.
- Every feature ships with pytest tests; run tests before finishing and report results.
- Do not change behavior defined here without asking. Never invent roles, statuses, categories or personal-data fields.

## TASK PROTOCOL
- Before implementing behavior, read this file and `docs/requirements.md`. Treat the rules in this file as binding; treat open clarification points in `docs/requirements.md` as unresolved until stakeholders confirm them.
- Keep business logic in services, provide pytest coverage for each feature, run the relevant tests before finishing, and update `docs/PROGRESS.md` with completed work and verification results.
- Report requirement gaps or conflicts. Do not change behavior defined here or resolve an open clarification point without asking.
