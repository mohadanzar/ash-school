# School Management System (ERP) - Architecture

Primary school (LKG to Grade 5), single school, FastAPI backend, PostgreSQL.

## 1. Decisions and Assumptions

| Topic | Decision |
|---|---|
| Scope | Single school (no tenant column). Can be extended later by adding `school_id`. |
| Grades | LKG, UKG, Grade 1 to 5 (7 grades). Each grade has one or more sections. |
| Streams | Dropped. Not applicable to primary school. Subjects only. |
| Database | PostgreSQL 15+ |
| Payments | Offline only. Fees are recorded manually (cash, cheque, UPI/bank transfer reference). No payment gateway. Receipts are generated as PDFs. |
| Students | Students do not log in (primary age). Parents/guardians log in. |
| Assessment | Same format for every grade (LKG to Grade 5): marks per subject plus grade bands, configurable through grading schemes. |
| Subjects | Urdu, Tamil, English, EVS, Maths, Science, Moral Instruction / Humanity. Hindi is removed and will be added in a future release (add it as a new subject row, no schema change). |
| Clients | Web app in React.js (admin, teachers, parents). Mobile app in Flutter (parents and teachers). Both consume this REST API. This deliverable covers the backend only. |
| Login | Email or phone + password for everyone, including parents. No OTP. |
| Notification channels | In-app and email for all announcements. SMS is used only for pending fee reminders. No WhatsApp. |
| Class coordinator | Each section has one teacher assigned as its coordinator. Subject teachers can also teach in that section. |
| AI | LLM through a provider adapter (default Claude API). Classical ML (scikit-learn) for predictions. |

## 2. Technology Stack

| Layer | Choice | Why |
|---|---|---|
| Framework | FastAPI (async) | Required. Automatic OpenAPI docs, Pydantic validation. |
| ORM | SQLAlchemy 2.0 (async) + Alembic | Mature, migrations. |
| Validation | Pydantic v2 | Request/response schemas. |
| Database | PostgreSQL | Relational integrity, JSONB, window functions for reports. |
| Cache / queue broker | Redis | Caching, rate limiting, job broker. |
| Background jobs | Celery (or ARQ) + Celery Beat | Notifications, PDF generation, nightly attendance prediction, fee reminders. |
| Auth | JWT access + refresh tokens, Argon2 password hashing | Stateless, rotating refresh tokens. |
| File storage | S3-compatible (MinIO locally, S3 in production) | Student documents, study materials, receipts, photos. |
| PDF | WeasyPrint or ReportLab | Report cards, receipts, financial reports. |
| Notifications | In-app (default), email (SMTP), SMS (fee reminders only) behind adapters | Pluggable channels. Mobile push (FCM) can be added later as another adapter. |
| Web client | React.js (separate repo), consumes `/api/v1` | Typed client can be generated from the OpenAPI spec. |
| Mobile client | Flutter (separate repo), consumes `/api/v1` | Same API and JWT flow as web. |
| AI | Provider adapter (Claude API), scikit-learn/pandas for ML | Insights, predictions, assistant. |
| Testing | pytest, pytest-asyncio, httpx, factory-boy | |
| Tooling | Ruff, mypy, pre-commit | |
| Deployment | Docker, docker-compose (dev), Nginx + Uvicorn/Gunicorn (prod), GitHub Actions CI | |
| Observability | structlog JSON logs, Prometheus metrics, Sentry | |

## 3. High-Level Architecture

```
 React web app (Admin, Teacher, Parent)  +  Flutter mobile app (Teacher, Parent)
                    |  HTTPS
              +-----v------+
              |   Nginx    |  TLS, rate limit
              +-----+------+
                    |
        +-----------v-----------+
        |   FastAPI application  |   modular monolith
        |  routers -> services   |
        |  -> repositories       |
        +---+-------+--------+---+
            |       |        |
     +------v--+ +--v----+ +-v---------+
     |PostgreSQL| | Redis | | S3/MinIO  |
     +----------+ +--+----+ +-----------+
                     |
              +------v-------+        +-------------------+
              | Celery worker |------> | Email/SMS/LLM      |
              | + Beat        |        +-------------------+
              +---------------+
```

Chosen style: **modular monolith**. One deployable, clear module boundaries. A school of this size does not need microservices, and modules can be split later because they communicate through service interfaces, not direct table access across modules.

## 4. Layered Design (per module)

```
Router (HTTP, auth dependency, schemas)
   -> Service (business rules, transactions, permission checks on data)
      -> Repository (SQLAlchemy queries only)
         -> Models (tables)
```

Rules:
- Routers contain no business logic.
- Services own transactions (`async with session.begin()`), emit domain events (e.g. `StudentAdmitted`, `PaymentRecorded`, `AttendanceMarked`).
- Event handlers (in `notifications` and `ai` modules) react to events through Celery tasks, which keeps modules decoupled.
- Repositories never call other modules' repositories; they call that module's service.

## 5. Project Structure

```
school-erp/
├── app/
│   ├── main.py                  # app factory, router registration
│   ├── core/
│   │   ├── config.py            # pydantic-settings
│   │   ├── security.py          # JWT, hashing
│   │   ├── permissions.py       # RBAC dependency
│   │   ├── database.py          # async engine/session
│   │   ├── exceptions.py        # error types + handlers
│   │   ├── events.py            # in-process event bus
│   │   ├── storage.py           # S3 adapter
│   │   └── pagination.py
│   ├── modules/
│   │   ├── administration/      # school, academic years, grades, sections, subjects, staff, users, roles
│   │   ├── students/            # admissions, profiles, guardians, enrollments, history
│   │   ├── teachers/            # teacher profiles, grade/subject assignments, specialists
│   │   ├── academics/           # attendance, timetable, exams, marks, report cards, assignments, materials
│   │   ├── communication/       # announcements, messaging, notifications, holidays, calendar
│   │   ├── activities/          # sports, science day, events, talent tracking
│   │   ├── finance/             # fees, invoices, payments, receipts, expenses, reports
│   │   └── ai/                  # insights, predictions, assistant
│   │       each module: models.py, schemas.py, repository.py, service.py, router.py, events.py
│   ├── workers/                 # celery app + tasks
│   └── templates/               # PDF/email templates
├── migrations/                  # alembic
├── tests/
├── docker/
├── docker-compose.yml
├── pyproject.toml
└── docs/ (Architecture.md, Database.md, API.md, Task.md)
```

## 6. Modules and Responsibilities

| # | Module | Covers |
|---|---|---|
| 1 | administration | School profile, academic years, grades, sections, subjects, staff, users, roles, permissions, audit log |
| 2 | students | Admission applications, registration, profiles, guardians, class allocation, academic history, documents |
| 3 | teachers | Teacher registration, grade-based teaching, subject/section assignments, specialists and visiting consultants |
| 4 | academics | Daily attendance, timetable, exams, marks, grades, report cards, assignments, study materials |
| 5 | communication | Announcements, parent-teacher messaging, notifications, holidays, events calendar |
| 6 | activities | Sports activities, science day, event registration, achievements, talent profiles |
| 7 | finance | Fee structures, assignment, collection, pending dues, receipts, expenses, reports |
| 8 | ai | Performance insights, attendance prediction, academic analysis, financial insights, assistant |

Cross-cutting: authentication, RBAC, audit logging, file storage, notifications, background jobs.

## 7. Authentication and Authorization

**Authentication**
- Login with email or phone + password for all users (staff and parents). No OTP.
- Admin or office staff creates parent accounts with a temporary password; the parent must change it on first login (`must_change_password`).
- Flutter app keeps tokens in secure storage (Keychain/Keystore); React keeps the access token in memory and the refresh token in an httpOnly cookie or secure storage.
- Access token 15 min, refresh token 7 days, stored hashed, rotated on use, revocable.
- Account lockout after repeated failures, password reset via email token.

**Authorization: RBAC plus data scoping**

Two checks on every request:
1. **Permission check** (can this role do this action?) via `require_permission("students:read")`.
2. **Scope check** (can this user touch this record?) in the service layer.

| Role | Scope rule |
|---|---|
| super_admin | Everything. |
| principal | Everything except system settings. |
| admin_staff (office) | Admissions, students, communication. |
| accountant | Finance module, read-only on students. |
| class_coordinator | Granted automatically to the teacher set as coordinator of a section (`sections.coordinator_teacher_id`). Own section: attendance, report card remarks, parent messages, class view. |
| teacher (base role) | Every teacher. Can see only: the sections and subjects they are assigned to, their own timetable, students in those sections, and marks/assignments/materials for their assigned (section, subject). |
| specialist | Assigned sections for their subject (art, music, PE, etc.). |
| parent | Only their linked children (via `student_guardians`). |

**Teacher login view (web and mobile):** after login a teacher sees (1) which classes they will take, from `teaching_assignments` plus any section they coordinate, (2) their weekly and today's timetable, and (3) the sections they coordinate, flagged as "coordinator". A teacher can be coordinator of one section and a subject teacher in several others. Coordinator status is data (a column on `sections`), not a separate account type, so it changes when the school reassigns the coordinator.

Permission codes follow `resource:action` (e.g. `attendance:mark`, `fees:collect`, `reports:view_financial`). Roles map to permissions through `role_permissions`. Custom roles are allowed.

## 8. Key Domain Rules

- **Academic year** is the top-level partition. Exactly one year is `is_current`. Sections, enrollments, fee structures, exams and timetables all belong to a year.
- **Enrollment** (student + section + year) is the unit for attendance, marks, fees and history. A student has one enrollment per year, so academic history is the list of enrollments plus promotion outcomes.
- **Promotion**: end of year, a promotion batch job creates next-year enrollments (promote, repeat, or leave).
- **Attendance**: one record per enrollment per date (daily). Marked by the section's class coordinator, editable within a configurable window, audited afterwards.
- **Marks** are locked when an exam is published. Unlocking requires permission and creates an audit entry.
- **Receipts** are immutable and sequentially numbered. Corrections are done by reversal entries, never by editing.
- **Money** is stored as `NUMERIC(12,2)`. No floats.
- **Soft delete** (`deleted_at`) for students, staff and guardians. Financial records are never deleted.

## 9. Notifications

Event -> notification service -> channel adapters.

| Event | Recipients | Channels |
|---|---|---|
| Announcement published (all categories, including holiday and event) | Target audience | In-app, email |
| Holiday declared | All parents/staff | In-app, email (sent as an announcement) |
| Student marked absent | Guardians | In-app, email |
| **Fee pending / overdue** | Guardians with dues | **In-app, SMS, email** |
| Receipt issued | Guardian | In-app, email |
| Report card published | Guardians | In-app, email |
| New parent-teacher message | Recipient | In-app, email |

SMS is used **only** for pending fee reminders. WhatsApp is not used. Mobile push (FCM) is not in scope now; the Flutter app reads in-app notifications from the API, and a push adapter can be added later without changing the event model.

Users can turn email off per notification type in `notification_preferences`, but announcements and fee-pending alerts cannot be turned off entirely (in-app is always on). Delivery attempts are logged for retries.

Indian SMS delivery needs a registered sender ID and pre-approved message templates (DLT). The fee reminder text is therefore a fixed template with variables (student name, amount, due date).

## 10. AI Module Design

All AI features are **read-only** over data and must respect RBAC.

| Feature | Approach |
|---|---|
| Student performance insights | SQL aggregates (trends, subject deltas, class percentile) + rule-based flags, then an LLM turns them into a short narrative for teachers/parents. |
| Attendance prediction | Nightly job. Features: past absence rate, weekday, month, recent streak, holiday adjacency. Gradient boosting or logistic regression gives risk of chronic absence per student. Stored in `attendance_predictions`. |
| Academic performance analysis | Class/section/subject comparison, distribution, exam-over-exam change. Output as charts data plus narrative. |
| Financial insights | Collection rate, overdue ageing, expense trend, month-end forecast, anomaly flags. |
| AI assistant | Tool-calling LLM. Tools are existing service functions (e.g. `get_attendance_summary`, `get_pending_fees`) invoked **with the caller's identity and permissions**. No raw SQL generation. Conversations stored in `ai_conversations`. |

Safeguards: no student PII sent to the LLM beyond what the question needs, parents can only query their own child's data, every AI answer logs which tools/data were used, and AI never writes or changes records. Insights are suggestions for staff, not automated decisions about children.

## 11. Security and Privacy (children's data)

- HTTPS everywhere, encrypted DB volumes and backups.
- Argon2 hashing, rate limiting on auth endpoints, CORS allow-list.
- Row-level scoping in services (see section 7). Optional PostgreSQL RLS for parent access in a later hardening phase.
- Audit log for create/update/delete on students, guardians, marks, fees and permissions (who, when, before/after JSON).
- Document uploads: type/size validation, virus scan hook, private bucket with pre-signed URLs.
- Data retention policy and export/delete procedure for alumni records.

## 12. Non-Functional Targets

| Area | Target |
|---|---|
| Scale | ~1,000 students, ~80 staff, ~2,000 guardians. Comfortable on one app instance plus one worker. |
| Latency | p95 under 300 ms for standard reads. Reports and PDFs run asynchronously. |
| Availability | 99.5%, nightly DB backups, tested restore. |
| Pagination | All list endpoints paginated (default 20, max 100). |
| Idempotency | `Idempotency-Key` header on payment/receipt creation. |
| Internationalization | Dates stored UTC, school timezone configurable. Text fields UTF-8 (regional language names supported). |

## 13. Environments and Deployment

- **dev**: docker-compose (api, worker, beat, postgres, redis, minio, mailhog).
- **staging/prod**: containers behind Nginx, managed PostgreSQL, managed Redis, S3.
- CI: lint, type-check, tests, build image. CD: run Alembic migrations then roll out.
- Config via environment variables (12-factor). Secrets in a secret manager.

## 14. Open Items (not blocking, decide later)

- SMS provider (needs DLT sender ID and template registration). Fee reminders only. Deferred until the system works end to end on the local machine. Until then the SMS adapter is a console/log stub, so no code changes are needed when the real provider is plugged in.
- Mobile push notifications for the Flutter app (future).
- Hindi subject (future).
- Transport and library modules (not in current scope).
