# School Management System - Implementation Task Plan

Backend: FastAPI + PostgreSQL. Primary school, LKG to Grade 5, single school, offline fee collection.
Clients (separate repos, built against this API): React.js web, Flutter mobile.
Subjects: Urdu, Tamil, English, EVS, Maths, Science, Moral Instruction / Humanity (Hindi later). Same marks-based grading for all grades.
Legend: `[ ]` todo, `[x]` done. Estimates assume one developer; halve the calendar time with two.

## Phase 0 - Project Setup (3 to 4 days)

- [ ] Create repo, `pyproject.toml`, Ruff, mypy, pre-commit
- [ ] Project structure as per Architecture.md section 5
- [ ] `docker-compose.yml` (api, worker, beat, postgres, redis, minio, mailhog)
- [ ] Settings via `pydantic-settings`, `.env.example`
- [ ] Async SQLAlchemy session, Alembic setup, base model (id, timestamps, soft delete mixin)
- [ ] Common utilities: pagination, error handlers, response schemas, logging (structlog)
- [ ] Health endpoint (`/health`), request ID middleware, CORS allow-list for the React web origin
- [ ] Publish `/openapi.json` in CI as an artifact so React and Flutter teams can generate typed clients
- [ ] CI pipeline (lint, type-check, test, build)
- [ ] Test harness: pytest, test database, factories, fixtures

**Done when:** `docker compose up` runs the API, a migration applies, CI is green.

## Phase 1 - Auth, Users, RBAC (1 to 1.5 weeks)

- [ ] `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, tokens tables + migrations
- [ ] Argon2 hashing, JWT access + rotating refresh tokens
- [ ] Password-only login for all users including parents (no OTP), lockout, temporary password with forced change on first login
- [ ] Refresh, logout, change/forgot/reset password
- [ ] Dynamic `class_coordinator` role resolved from `sections.coordinator_teacher_id`
- [ ] `require_permission()` dependency and scope helpers
- [ ] Seed roles and permission codes
- [ ] User and role management endpoints
- [ ] Audit log service (decorator/event based) + endpoint
- [ ] Rate limiting on auth endpoints
- [ ] Tests: login flows, permission denial, token rotation

## Phase 2 - Administration (1 to 1.5 weeks)

- [ ] School profile (single row) endpoints
- [ ] Academic years (single current year constraint, activate, close)
- [ ] Grades seed (LKG to Grade 5), sections CRUD
- [ ] Assign class coordinator to a section (one section per teacher per year)
- [ ] Subjects CRUD and grade-subject mapping (no streams). Seed: Urdu, Tamil, English, EVS, Maths, Science, Moral Instruction / Humanity
- [ ] Seed grade-subject mapping: LKG and UKG without Science; Grades 1 to 5 with all seven
- [ ] Departments, staff CRUD (soft delete), optional login creation
- [ ] Staff leaves and staff attendance
- [ ] File upload service (S3/MinIO, pre-signed URLs)
- [ ] Tests for constraints (one current year, unique section per grade/year)

## Phase 3 - Student Management (2 weeks)

- [ ] Models: students, guardians, student_guardians, documents, previous_schools
- [ ] Admission applications workflow (submit, review, interview, decision, admit)
- [ ] Admit action creates student, guardian(s), enrollment, fee assignment in one transaction
- [ ] Student CRUD, search, filters, photo and document upload
- [ ] Guardian linking (primary, emergency, pickup rights, fee responsibility)
- [ ] Parent account creation and child-scoped access
- [ ] Enrollments: allocation, capacity check, roll number generation, section change
- [ ] Student history and summary endpoints
- [ ] Bulk CSV import/export with validation report
- [ ] Encrypt sensitive fields (e.g. national ID) at application level
- [ ] Promotion: preview + execute batch (promote, repeat, graduate after Grade 5)

## Phase 4 - Teacher Management (1 week)

- [ ] Teachers table (extends staff), qualifications
- [ ] Grade eligibility (grade-based teaching)
- [ ] Specializations and consultant details, consultant sessions
- [ ] Teaching assignments (section + subject + teacher) with eligibility validation
- [ ] Workload endpoint, specialist directory
- [ ] Teacher home endpoints: `/teachers/me/classes` (classes I take), `/teachers/me/timetable`, `/teachers/me/coordinator-section`
- [ ] `/me` returns coordinator section and teaching summary for teachers
- [ ] Teacher scope enforcement helper (own sections/subjects) reused by later modules

## Phase 5 - Academic Management (3 to 4 weeks)

### 5a. Attendance (1 week)
- [ ] Models and bulk mark endpoint (section's class coordinator only)
- [ ] Edit window and audit on late edits
- [ ] Section submission tracking, unmarked-section report
- [ ] Student/section monthly summaries, defaulters report
- [ ] Event: absence -> guardian notification (stub until Phase 6)

### 5b. Timetable (4 to 5 days)
- [ ] Periods, timetable entries, unique constraints for section and teacher clashes
- [ ] Weekly timetable replace endpoint with validation messages
- [ ] Substitutions, free teachers lookup, teacher timetable

### 5c. Exams, marks, grades (1 to 1.5 weeks)
- [ ] One marks-based grading scheme and bands for all grades (LKG to Grade 5)
- [ ] Exam types, exams, exam subjects, exam schedule
- [ ] Marks entry (bulk, absent flag, teacher scope check)
- [ ] Publish and lock, audited unlock
- [ ] Results with grade calculation and section rank

### 5d. Report cards (1 week)
- [ ] Report card generation job (snapshot totals, items, attendance)
- [ ] Co-scholastic assessments, remarks, approval flow
- [ ] One PDF report card template for all grades, school logo
- [ ] Publish to parents, download endpoint

### 5e. Assignments and materials (4 days)
- [ ] Assignments CRUD, publish, completion tracking, parent submission
- [ ] Study materials upload/list by grade and subject

## Phase 6 - Communication (1.5 to 2 weeks)

- [ ] Notification service with channel adapters: in-app and email for all announcements; SMS adapter used only for pending fees (no WhatsApp, no push yet). SMS adapter is a console/log stub for local development; real provider later
- [ ] Local email via mailhog so announcements can be checked without a real mail server
- [ ] Celery tasks, retries, delivery log, user preferences
- [ ] Announcements with audience targeting, scheduling, read receipts, delivered in-app + email
- [ ] Parent-teacher message threads and messages
- [ ] Meeting requests and confirmation
- [ ] Holidays (with auto-announcement) and calendar events
- [ ] Merged `/calendar` endpoint (holidays, events, exams, meetings)
- [ ] Wire events: absence, report card published, announcement, assignment, holiday

## Phase 7 - Events and Sports (1 to 1.5 weeks)

- [ ] Categories, sports catalogue
- [ ] Activity events, sport items, registration with parental consent flag
- [ ] Results entry and leaderboard
- [ ] Science Day: projects, members, scoring, awards
- [ ] Achievements and certificates
- [ ] Sports talent profiles and `/talent/sports` query (students good at sports)
- [ ] Optional fitness records

## Phase 8 - Finance (2.5 to 3 weeks)

- [ ] Fee categories, structures with items, concessions, clone to next year
- [ ] Fee assignment per enrollment (single and bulk by grade)
- [ ] Invoice generation (monthly/term), late fine logic
- [ ] Offline payment recording (cash, cheque, UPI, bank transfer), partial payments, idempotency key
- [ ] Gap-free receipt numbers (DB sequence), receipt PDF, void with audit
- [ ] Payment reversal (bounced cheque) and refunds
- [ ] Pending payments list, overdue status job, pending-fee reminders (SMS + in-app + email) using a fixed approved SMS template
- [ ] Vendors, expense categories, expenses with approval, bill upload
- [ ] Budgets and budget vs actual
- [ ] Financial reports (collection, outstanding ageing, income vs expense, grade-wise, day book) with CSV/PDF export
- [ ] Parent fee ledger view
- [ ] Tests: payment math, partial payments, concurrency on receipt numbers, reversal

## Phase 9 - AI Insights and Assistant (2.5 to 3 weeks)

- [ ] LLM provider adapter (Claude API) with timeouts, retries, cost logging
- [ ] Data-access tool layer (read-only service functions with caller permissions)
- [ ] Student performance insights (trend, weak subjects, narrative)
- [ ] Academic analysis (section/subject comparisons, distribution)
- [ ] Attendance prediction: feature pipeline, model training, nightly scoring job, `ml_model_runs`
- [ ] Financial insights (collection trend, overdue risk, expense anomalies, forecast)
- [ ] AI assistant chat with tool calling, streaming (SSE), conversation storage
- [ ] Privacy controls: minimal data to LLM, role-scoped answers, source logging
- [ ] Evaluation set of sample questions per role; test that parents cannot see other children
- [ ] Rate limiting and usage dashboard

## Phase 10 - Dashboards, Reports, Hardening (1.5 to 2 weeks)

- [ ] Admin, teacher and parent dashboard endpoints
- [ ] General reports (strength, class performance)
- [ ] Performance: indexes review, query plans, caching of dashboards
- [ ] Security review: authz tests per endpoint, input validation, file upload checks
- [ ] Optional: PostgreSQL RLS for parent access
- [ ] Backup and restore drill, data retention policy
- [ ] Load test (target p95 under 300 ms for reads)
- [ ] Observability: metrics, Sentry, alerting
- [ ] API docs polish and Postman/OpenAPI export

## Phase 11 - Deployment and Handover (1 week)

- [ ] Production Docker images, Nginx, TLS
- [ ] Managed Postgres/Redis/S3 setup, secrets management
- [ ] CD pipeline with migrations
- [ ] Seed production data (grades, roles, subjects, fee categories)
- [ ] Data migration scripts for existing student/fee records (if any)
- [ ] Admin/user guides, runbook
- [ ] User acceptance testing with school staff

## Suggested Order and Milestones

| Milestone | Phases | Outcome |
|---|---|---|
| M1 Foundation | 0 to 2 | Secure API, school setup, staff |
| M2 Core operations | 3 to 5a, 5b | Admission to daily attendance and timetable |
| M3 Academics complete | 5c to 5e | Exams, marks, report cards |
| M4 Engagement | 6, 7 | Parent communication, events, sports |
| M5 Money | 8 | Fee collection and expense tracking |
| M6 Intelligence | 9 | AI insights and assistant |
| M7 Launch | 10, 11 | Hardened, deployed |

Total estimate: about 18 to 24 weeks for one developer, depending on testing depth and frontend work (not included).

## Definition of Done (every task)

- [ ] Alembic migration included and reversible
- [ ] Pydantic schemas and OpenAPI docs accurate
- [ ] Permission and scope checks implemented
- [ ] Unit and API tests, including a forbidden-access test
- [ ] Audit logging for sensitive writes
- [ ] No N+1 queries on list endpoints

## Risks and Open Questions

| Item | Note |
|---|---|
| Frontend | React.js web and Flutter mobile are separate projects (not in this estimate). They build against this API using the generated OpenAPI spec. |
| SMS provider | Deferred. Build and test everything locally first with a console/log SMS stub (fee reminders appear in the logs and in the delivery table). Later, choose a provider and register the sender ID and message template (DLT), which can take days, then switch the adapter by configuration. In-app and email work without it. |
| Push notifications | Not in scope. Flutter app reads in-app notifications from the API. Add FCM later if wanted. |
| Report card layout | Same format for all grades. Confirm the exact layout, grade bands (e.g. A1 to E) and pass marks. |
| Subjects by grade | Confirmed: LKG and UKG take Urdu, Tamil, English, Maths, EVS, Moral Instruction. Grades 1 to 5 are assumed to take all seven (adds Science). Please confirm. |
| Hindi | Planned for a future release: add as a subject row and grade mapping. |
| Fee rules | Confirm instalment schedule, late fine rules, sibling concessions. |
| Child data privacy | Confirm local regulations and consent wording for parents. |
| Parent passwords | Parents get a temporary password from the school and must change it on first login. Confirm how it is handed over (printed slip, email, or SMS is not used for this). |
| Online payments | Currently offline only. A gateway can be added later by extending `fee_payments`. |

## Build notes (deviations from the original design)
- Class coordinators do not hold `attendance:update`; corrections outside the edit window are done by the principal/admin.
- Uploaded files are served through an authenticated `GET /files/{path}`; there is no public static mount and no `/files/{id}/download-url`.
- Rate limits: 10/min per IP on login-type routes, 30/min per user on AI routes, 300/min otherwise.
- `/me` returns each child's `section_id` for parents.
- Not wired in the web UI: admission applications flow, CSV import/export of students, bulk section allocation, role/permission editing, staff leave, audit log viewer, consultant sessions.
