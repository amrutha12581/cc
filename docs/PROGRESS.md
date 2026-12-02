# Prompt 1 Progress

## Completed

- Extracted the use case specification from `AI_Based_College_Complaint_Management_Use_Case_Document.docx` into `docs/requirements.md`, preserving the section headings, tables, and open clarification list.
- Confirmed the original Word document remains in `docs/`.
- Added the required `TASK PROTOCOL` section to `AGENTS.md`; its existing product and security rules were retained.
- Added a root `Makefile` and setup, start, and test scripts for Windows (`.bat`) and macOS/Linux (`.sh`) under `scripts/`.
- Updated the root README with the one-click scripts and local URLs.

## Requirements comparison findings

- **Conflict to clarify:** The use case's Proctor actor and UC-11 describe adding/removing students from a Proctor's roster. `AGENTS.md` says assignments are created through CLI import scripts. Decide whether roster assignment changes are CLI-only or whether Proctors can make them in the application.
- **Rule missing from `AGENTS.md`:** The use case's business rules say each student has at most one active Proctor at a time, while one Proctor may have multiple students. `AGENTS.md` refers to a student's current Proctor but does not explicitly state this cardinality constraint.
- **Decision update:** UC-01 says an inactive account must be denied access. The user later directed that inactive status must not deny login; `AGENTS.md` now records that rule. `docs/requirements.md` remains a faithful source extraction.
- The use case asks who may access older academic complaints after a student is reassigned to another Proctor. This remains an open clarification in the source document; it has not been inferred here.

The requested intentional AGENTS.md extensions (category set, complainant editing/withdrawal, HOD/Principal cardinality, USN/PNO login, generated passwords, and Excel/Word import) are not reported as conflicts.

## Verification

- Backend pytest: 1 passed.
- Frontend production build: passed.
- Local API check: `GET /health` returned `{"status":"ok"}`.
- GNU Make 3.81 installed with winget; the project Makefile dry-run for `setup`, `start`, and `test` passed.
- Catch-up scripts are provided but have not been run as a combined setup/start/test workflow.

## Follow-up decision

The user clarified that an inactive account must not be denied login solely because it is inactive. This decision is recorded in `AGENTS.md`. The source use-case extraction in `requirements.md` remains unchanged and retains its original UC-01 wording.

## Prompt 2: Database models and migrations

- Added SQLAlchemy 2.x models for departments, users/profiles, Proctor assignments, complaints, revisions, attachments, messages, status history, escalations, notifications, priority history, and audit log.
- Added enum and CHECK constraints, UTC-aware timestamps, foreign-key indexes, the assigned-authority/status index, and partial unique indexes for active HODs, the Principal, and active Proctor assignments. Login IDs are uppercased and case-insensitively unique.
- Connected model metadata to Alembic and added the initial schema revision. SQLite migration upgrade/downgrade/re-upgrade succeeded; PostgreSQL offline DDL emitted all enum types and partial indexes.
- Added isolated fresh-database pytest fixtures, an initial-migration smoke test, database invariant tests, and ORM optimistic locking for complaint revisions. `python -m pytest`: 13 passed.
- Added `docs/er-diagram.md`; the start scripts now apply pending migrations before starting services.
- SQLite reflection cannot compare expression-based indexes; the case-insensitive login index is explicitly included in the migration and was verified in the migrated SQLite database.

## Prompt 3: Data import, credentials, and role setup

- Added Excel/Word/CSV readers with the requested aliases, first-ten-row header detection, merged-cell-safe Word tables, duplicate/blank row diagnostics, numeric-ID warnings and scientific-notation rejection.
- Added the workbook validator, template generator and fake sample workbook/docx files, plus deliberately invalid xlsx/docx/csv examples. The setup loader validates first, supports `--dry-run` / `--skip-bad-rows`, applies account changes in one database transaction, auto-assigns Proctors, and leaves existing passwords unchanged on re-runs.
- Added account services and CLI commands for departments, student/teacher imports, HOD/Principal setup and replacement, Proctor assignment changes, and password reset/regeneration. Password hashes stay in the database; a one-time XLSX and optional A4 PDF are permission-restricted where supported and never printed to the terminal.
- Added Windows and macOS/Linux make-template/load-data helpers. The load helper validates before prompting, applies migrations only after confirmation, and then runs the transaction.
- Tests cover roster aliases and formats, unsafe IDs, DOCX tables, duplicate IDs and USN/PNO collisions, setup-workbook validation, dry-run and rejected-workbook no-write behavior, idempotent password preservation, generated credential/hash matching, HOD complaint reassignment/demotion, Principal replacement constraints, Proctor distribution and password reset. `python -m pytest` from `backend/`: 24 passed.
- Known operational decision: replacing a Principal requires `--former-principal-department CODE` to satisfy the required department on a demoted staff account. Confirm the appropriate department for a specific former Principal when running that command.
- Sample workbook `load-all --dry-run` validation passed (10 students, 5 teachers, 4 roles). The macOS/Linux shell helpers were not executed on this Windows environment.

## Prompt 4: Login and role-based access

- Added `POST /api/auth/login`, `POST /api/auth/change-password`, and `GET /api/auth/me`, plus current-user and role-guard dependencies. Bearer tokens identify the login ID only; the active user and current role are reloaded from the database for every protected request. Proctors satisfy Staff guards.
- Added five-failure/15-minute lockout, generic login failures, forced password-change gating, current-password confirmation, minimum-length and letter/digit checks, and protection against reusing the current password. Generated passwords now guarantee a letter and digit so they satisfy the same policy.
- Added a USN / PNO sign-in form and first-login password-change UI. JWTs are kept in memory; Vite proxies `/api` to the backend during development.
- Verification: backend `python -m pytest -p no:cacheprovider`: 31 passed (one existing Starlette/httpx deprecation warning); frontend `npm run build`: passed. Tests used isolated temporary databases; no loader or project database was run.
- **Rule conflict:** this prompt explicitly requires inactive accounts to be denied, which reverses the earlier user decision and the current AGENTS.md rule that an inactive marker alone must not block login. Prompt 4 was implemented as the latest instruction requires; AGENTS.md remains unchanged and needs reconciliation.

## Prompt 5: Proctor-student management

- Added Proctor-only endpoints to list/search department students, add an unassigned same-department student, and end an owned active assignment. Responses expose only student USN/name and an `already_assigned` boolean; they never expose another Proctor's identity.
- Added `app/services/proctor_service.py` for role/department checks and assignment operations. Add/remove keep `StudentProfile.current_proctor_id` synchronized with assignment state in the same transaction. The database partial unique index remains the final concurrency guard. Removal preserves complaints and history and leaves existing complaint authority assignments intact.
- Added tests for roster/search, successful assignment, duplicate/other-Proctor conflicts, cross-department rejection, removal preservation, 403/404 authorization, and concurrent adds.
- Verification: `python -m pytest -p no:cacheprovider -q` from `backend/`: 37 passed (one existing Starlette/httpx deprecation warning). Tests use fresh temporary databases; no data loader or project database was run.
- The prompt specifies that an old Proctor retains read-only access to open academic complaints after removal. The complaint visibility/access service is not implemented yet, so this change preserves the complaint assignment and history, but that read-only policy still needs enforcement when complaint APIs are added.

## Prompt 6: Complaint submission and image upload

- Added authenticated multipart `POST /api/complaints` for student and staff submissions, with role-specific category validation, sanitized title/description limits, selected-category routing, complaint reference generation, Pending status, and an initial status-history row.
- Added `route_complaint`, `analyze_complaint`, and `assess_priority` service hooks. Routing sends academic reports to the student's active Proctor, department/infrastructure reports to the department HOD, OTHER to the Principal, and staff STUDENT_RELATED to the target student's Proctor or department HOD fallback. Missing routing targets and unknown target USNs return clear 422 errors.
- Complaint/attachment metadata are committed together. Images are limited to three and 5 MB each, validated by Pillow magic/content, restricted to JPG/PNG/WEBP with matching extensions, re-encoded without source metadata, and stored with UUID names under the configured private upload directory. Failed validation or database commit leaves no partial complaint or stored image.
- Added staff-only `GET /api/users/students/lookup?usn=` returning only USN/name, plus `GET /api/attachments/{id}` guarded by centralized `can_view_complaint` in `app/services/access.py`. Current visibility grants complainant access only; authority/forwarded visibility is an explicit TODO for later workflow work.
- Added submission, role/category/text/routing validation, image failure, rollback cleanup, lookup role guard, and attachment privacy tests. Verification: `python -m pytest -p no:cacheprovider -q --tb=short` from `backend/`: 49 passed (one existing Starlette/httpx deprecation warning). Tests use isolated temporary databases and upload folders.
- No database schema change was needed; existing complaint, attachment and status-history models cover this flow. Pillow was added as an application dependency.

## Prompt 7: AI classification and seriousness

- Added the `AIProvider` protocol and validated `AIResult`, with an offline scikit-learn TF-IDF/LogisticRegression category model and separate seriousness classifier. Configured safety keywords override seriousness to level 5 for both local and LLM results.
- Added the JSON-schema LLM provider using `LLM_API_KEY`, `LLM_API_URL`, and `LLM_MODEL`, with one retry and strict Pydantic response validation. Provider initialization and inference run under the configured timeout; failures/invalid results mark AI status FAILED while leaving the complaint Pending, routed, and usable. `process_failed_ai()` retries failed records.
- Added a tracked synthetic corpus at `data/ai_training.csv` with 240 rows covering all requested subject areas. Setup scripts train models automatically, and LocalProvider trains again if either model artifact is missing. Artifacts are ignored by git.
- Complaint submission now analyzes the committed record. Successful results persist AI category, confidence output usage, seriousness and reason, set AI status OK, and set the mismatch flag without changing authority routing. STUDENT_RELATED selection suppresses mismatch.
- Added `docs/ai-evaluation.md` from a deterministic stratified 80/20 holdout: 240 examples, category accuracy 1.000, seriousness accuracy 0.979. These are synthetic-corpus development metrics, not real-world validation.
- Added AI contract, safety override, mismatch, failure/invalid output, timeout, scheduler retry and LLM retry tests. Verification: full backend suite via `backend/.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q --tb=short`: 57 passed (one existing Starlette/httpx deprecation warning). The AI-specific suite after the invalid-output test: 8 passed.
- Updated complaint seriousness persistence to an integer plus reason in the initial migration; the migration tests passed as part of the full suite. Added scikit-learn to backend requirements and AI provider settings to `.env.example`.

## Prompt 8: Automatic routing

- Moved category-based assignment into `app/services/routing_service.py`. It resolves the complainant and selected category, sets the authority and target student where applicable, and runs within the complaint creation transaction before the post-commit AI analysis.
- Implemented student ACADEMIC to current active Proctor; DEPARTMENT/INFRASTRUCTURE to the complainant department's active HOD; OTHER to the active Principal; and staff STUDENT_RELATED to the target student's active Proctor with department HOD fallback. Missing authorities return 422 with a department-specific HOD message or Principal/Proctor guidance.
- Added `COMPLAINT_ASSIGNED` in-app notifications for the resolved authority in the same transaction as complaint, status history and attachments. Routing snapshots authority on creation; later Proctor reassignments do not rewrite existing complaints.
- Tests cover every routing path including target Proctor fallback to HOD, missing HOD/Principal with no partial records, department isolation, infrastructure routing away from Principal, authority notifications, and Proctor reassignment affecting new complaints only.
- Verification: full backend suite via `backend/.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q --tb=short`: 61 passed (one existing Starlette/httpx deprecation warning). Focused complaint submission/routing suite: 16 passed. Tests use fresh temporary databases.

## Prompt 9: Complainant edit and withdrawal

- Added `PATCH /api/complaints/{id}` with owner-only checks, expected-version conflict handling, resolved/withdrawn guards, Pending-only category changes, text/image validation, attachment removal/addition, and the three-image total limit. A successful edit stores the old values and change details in `complaint_revisions`, increments the complaint version, retains status/messages, re-routes category changes, records the authority transition, notifies old/new/current authorities, and reruns AI/priority before one database commit.
- Added `POST /api/complaints/{id}/withdraw`; it records withdrawal time/reason without changing status or deleting messages, history, attachments, or complaint data. Withdrawn/resolved complaints are skipped by priority assessment; withdrawn complaints cannot be edited, withdrawn again, or messaged under the centralized `can_message_complaint` policy.
- Expanded centralized complaint visibility to current authorities, department HOD position history, Proctor assignments, escalated read-only authorities, and the Principal only when assigned/forwarded. Added authorized complaint detail and revision-history reads so authorities can see revisions for complaints they can view.
- Tests cover edit/version/ownership/state conflicts, category move HOD-to-Principal, Principal visibility boundaries, category restrictions in progress, attachment count/removal, withdrawal preservation and guards, messaging/reassessment checks, and authority access to withdrawn complaints/revisions.
- Verification: full backend suite via `backend/.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q --tb=short`: 70 passed (one existing Starlette/httpx deprecation warning). Tests use fresh temporary databases and upload directories.

## Prompt 10: Priority scoring and automatic reassessment

- Implemented configurable seriousness weights (1–5: 0/10/25/45/65), a 2-point daily age bonus capped at 20, Low/Medium/High/Critical thresholds (20/40/70), and a 15-minute reassessment interval. Level 5 is always at least High. Full-day age increments are used.
- Added priority assessment for creation, edits and AI retries; failed AI defaults to Medium. Reassessment excludes resolved and withdrawn complaints, only raises automatic priority, preserves manual overrides, and records priority changes. Added a reason field for manual overrides and priority history.
- Added authority-only `PATCH /api/complaints/{id}/priority`, priority-descending/oldest-first authority list ordering, APScheduler startup/shutdown for reassessment and failed-AI processing, and the `run-reassessment` CLI command. Added a follow-up Alembic revision for override/history reasons. Scoring details are in `docs/priority-scoring.md`.
- Added frozen-time scoring, severity ordering, closed/withdrawn exclusion, idempotence, override, failed-AI, query ordering, CLI and scheduler tests. Updated the withdrawal lifecycle assertion to reflect the configured seriousness-1 score (Low).
- Verification: full backend suite via `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q --tb=short`: 79 passed (one existing Starlette/httpx deprecation warning). After the follow-up migration was added, migration and priority tests: 10 passed. Tests use isolated temporary databases and upload directories.

## Prompt 11: Access control, listing and tracking

- Finalized `can_view_complaint` and `visible_complaints_query` as the centralized access policy for complaint details, lists, dashboards, revision history and private attachments. Access distinguishes complainants, current authorities, former authorities and assigned-student Proctors; HOD position access is department-scoped and retained for historical department routing. STUDENT_RELATED complaints grant HOD position access only when actually routed or forwarded through that position, not when routed to a Proctor. Demoted HODs do not retain HOD scope; Principal visibility remains restricted to assigned/forwarded complaints.
- Added paginated `GET /api/complaints` filters for status, priority, category, withdrawal, search and date range. Withdrawn complaints are hidden by default. Authority results sort by priority then age; complainant results sort newest first. Added `GET /api/dashboard/summary` counts by status and priority within the same visible active scope.
- Complaint list/detail responses now include attachment metadata, assigned authority name, access level, edit/withdraw flags, and AI category/seriousness/mismatch only for authorized authorities. Unauthorized detail, revision and attachment requests return 404.
- Added `tests/test_access_matrix.py`, parametrized across five roles, five categories and seven access situations, exercising list, detail, attachment, message permission, revision history, search and dashboard scope. Explicit Principal denial coverage includes Proctor-only ACADEMIC and HOD-only DEPARTMENT/INFRASTRUCTURE complaints.
- A previous Prompt 9 test expected a former department HOD to lose access after a category reroute. Updated it to follow AGENTS.md: the department HOD position retains access to complaints historically routed there.
- No message send/read API or consolidated status/escalation/message timeline endpoint exists yet. This access matrix verifies the `can_message_complaint` policy and the existing authorized revision-history endpoint; message APIs and full activity-history presentation remain for their respective workflow prompts.
- Verification: full backend suite via `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q --tb=short`: 258 passed (one existing Starlette/httpx deprecation warning). Access matrix: 177 parameterized role/category/situation cases passed, plus the HOD position routing regression test. Tests use fresh isolated databases and temporary upload folders.
