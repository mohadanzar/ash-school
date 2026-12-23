# School Management System - REST API Design

Base URL: `/api/v1`. FastAPI auto-generates interactive docs at `/docs` (Swagger) and `/redoc`.

## 1. Conventions

| Topic | Rule |
|---|---|
| Format | JSON, UTF-8. Dates `YYYY-MM-DD`, timestamps ISO 8601 UTC. |
| Auth | `Authorization: Bearer <access_token>` on all endpoints except those marked **public**. |
| IDs | UUID strings (grades, periods and other small lookup tables use integers). |
| Pagination | `?page=1&page_size=20` (max 100). Response: `{ "items": [...], "total": 240, "page": 1, "page_size": 20 }`. |
| Sorting / filtering | `?sort=-created_at&status=active&grade_id=3&q=search text`. |
| Idempotency | `Idempotency-Key` header required on `POST /finance/payments`. |
| Methods | GET read, POST create/action, PUT full update, PATCH partial update, DELETE remove (soft delete where applicable). |
| Permissions | Each endpoint lists the required permission code. Data scope rules (own class, own child) are enforced in addition. |
| Clients | React.js web app and Flutter mobile app use the same endpoints. CORS allow-list covers the web origin. Flutter does not need CORS. Generate typed clients from `/openapi.json`. |

### Error format
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human readable message",
    "details": [{ "field": "date_of_birth", "issue": "must be in the past" }]
  }
}
```
| HTTP | Code |
|---|---|
| 400 | `BAD_REQUEST` |
| 401 | `UNAUTHENTICATED` |
| 403 | `FORBIDDEN` |
| 404 | `NOT_FOUND` |
| 409 | `CONFLICT` (duplicate, locked record) |
| 422 | `VALIDATION_ERROR` |
| 429 | `RATE_LIMITED` |
| 500 | `INTERNAL_ERROR` |

## 2. Authentication and Account

| Method | Path | Description | Permission |
|---|---|---|---|
| POST | `/auth/login` | Email/phone + password (all users, including parents; no OTP). Returns access and refresh tokens | public |
| POST | `/auth/refresh` | Rotate refresh token | public |
| POST | `/auth/logout` | Revoke refresh token | authenticated |
| POST | `/auth/forgot-password` | Send reset link | public |
| POST | `/auth/reset-password` | Complete reset | public |
| POST | `/auth/change-password` | Change own password | authenticated |
| GET | `/me` | Current user, roles, permissions. Parents: linked children. Teachers: `coordinator_section` (or null) and `teaching_summary` | authenticated |
| PATCH | `/me` | Update own profile | authenticated |

Login response:
```json
{ "access_token": "...", "refresh_token": "...", "token_type": "bearer", "expires_in": 900,
  "user": { "id": "...", "full_name": "...", "roles": ["teacher", "class_coordinator"], "permissions": ["attendance:mark"] } }
```

`class_coordinator` is added to the role list automatically when the teacher is the coordinator of a section for the current academic year. If `must_change_password` is true (new parent or staff account with a temporary password), the client must send the user to the change-password screen first.

## 3. Administration

### School and academic years
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/school` | School profile | authenticated |
| PUT | `/school` | Update profile | `school:update` |
| GET | `/academic-years` | List years | `academic_years:read` |
| POST | `/academic-years` | Create | `academic_years:create` |
| PATCH | `/academic-years/{id}` | Update | `academic_years:update` |
| POST | `/academic-years/{id}/activate` | Make current year | `academic_years:update` |
| POST | `/academic-years/{id}/close` | Close year | `academic_years:update` |

### Grades, sections, subjects
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/grades` | LKG to Grade 5 | authenticated |
| GET | `/sections?academic_year_id=&grade_id=` | List sections | `sections:read` |
| POST | `/sections` | Create section | `sections:create` |
| GET | `/sections/{id}` | Section detail with coordinator, strength | `sections:read` |
| PATCH | `/sections/{id}` | Update (capacity, room) | `sections:update` |
| PUT | `/sections/{id}/coordinator` | Assign or change the class coordinator `{teacher_id}` (one section per teacher per year; teacher must be eligible for the grade) | `sections:update` |
| DELETE | `/sections/{id}` | Delete if empty | `sections:delete` |
| GET | `/sections/{id}/students` | Students in section | `sections:read` |
| GET | `/subjects` | List subjects | `subjects:read` |
| POST | `/subjects` | Create | `subjects:create` |
| PATCH | `/subjects/{id}` | Update | `subjects:update` |
| DELETE | `/subjects/{id}` | Delete if unused | `subjects:delete` |
| GET | `/grades/{id}/subjects` | Subjects for a grade | `subjects:read` |
| PUT | `/grades/{id}/subjects` | Set grade-subject mapping | `subjects:update` |

### Staff
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/staff?staff_type=&status=&q=` | List staff | `staff:read` |
| POST | `/staff` | Create staff (optionally create login) | `staff:create` |
| GET | `/staff/{id}` | Detail | `staff:read` |
| PATCH | `/staff/{id}` | Update | `staff:update` |
| DELETE | `/staff/{id}` | Soft delete | `staff:delete` |
| GET | `/departments` / POST / PATCH | Departments | `staff:*` |
| GET/POST | `/staff/{id}/leaves` | Leave requests | `staff:read` / `leaves:create` |
| PATCH | `/leaves/{id}/decision` | Approve or reject | `leaves:approve` |
| POST | `/staff-attendance/bulk` | Mark staff attendance | `staff_attendance:mark` |
| GET | `/staff-attendance?date=` | View | `staff_attendance:read` |

### Users, roles, permissions
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/users` | List users | `users:read` |
| POST | `/users` | Create user | `users:create` |
| PATCH | `/users/{id}` | Update, activate/deactivate | `users:update` |
| POST | `/users/{id}/reset-password` | Admin-initiated reset | `users:update` |
| PUT | `/users/{id}/roles` | Assign roles | `roles:assign` |
| GET | `/roles` | List roles with permissions | `roles:read` |
| POST | `/roles` | Create custom role | `roles:create` |
| PUT | `/roles/{id}/permissions` | Set role permissions | `roles:update` |
| DELETE | `/roles/{id}` | Delete non-system role | `roles:delete` |
| GET | `/permissions` | All permission codes | `roles:read` |
| GET | `/audit-logs?entity_type=&user_id=&from=&to=` | Audit trail | `audit:read` |

## 4. Student Management

### Admissions
| Method | Path | Description | Permission |
|---|---|---|---|
| POST | `/admissions/applications` | Submit application (office staff, or public form if enabled) | `admissions:create` |
| GET | `/admissions/applications?status=&grade_id=` | List | `admissions:read` |
| GET | `/admissions/applications/{id}` | Detail | `admissions:read` |
| PATCH | `/admissions/applications/{id}` | Update details | `admissions:update` |
| POST | `/admissions/applications/{id}/schedule-interview` | Set interview | `admissions:update` |
| POST | `/admissions/applications/{id}/decision` | `approve`, `reject`, `waitlist` | `admissions:decide` |
| POST | `/admissions/applications/{id}/admit` | Create student, guardian, enrollment, fee assignment | `admissions:admit` |

`admit` request:
```json
{ "section_id": "uuid", "admission_date": "2026-06-10", "roll_number": 12, "fee_concession_id": null }
```

### Students
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/students?section_id=&grade_id=&status=&q=` | List | `students:read` |
| POST | `/students` | Direct registration | `students:create` |
| GET | `/students/{id}` | Full profile | `students:read` (teachers: own sections, parents: own children) |
| PATCH | `/students/{id}` | Update | `students:update` |
| DELETE | `/students/{id}` | Soft delete | `students:delete` |
| POST | `/students/{id}/photo` | Upload photo | `students:update` |
| GET/POST | `/students/{id}/documents` | Documents | `students:read` / `students:update` |
| DELETE | `/students/{id}/documents/{doc_id}` | Remove | `students:update` |
| POST | `/students/{id}/status` | Transfer, withdraw, graduate | `students:update` |
| GET | `/students/{id}/history` | Academic history (enrollments, results, report cards) | `students:read` |
| GET | `/students/{id}/summary` | Attendance %, latest results, fee dues, achievements | `students:read` |
| POST | `/students/import` | Bulk CSV import | `students:import` |
| GET | `/students/export` | CSV export | `students:export` |

### Guardians
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/students/{id}/guardians` | Guardians of a student | `students:read` |
| POST | `/students/{id}/guardians` | Add/link guardian (create new or link existing) | `guardians:create` |
| PATCH | `/students/{id}/guardians/{guardian_id}` | Update relationship, primary flag, pickup rights | `guardians:update` |
| DELETE | `/students/{id}/guardians/{guardian_id}` | Unlink | `guardians:update` |
| GET | `/guardians/{id}` | Guardian profile and children | `guardians:read` |
| PATCH | `/guardians/{id}` | Update | `guardians:update` |
| POST | `/guardians/{id}/create-login` | Create parent account | `users:create` |

### Class allocation and promotion
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/enrollments?academic_year_id=&section_id=` | List | `enrollments:read` |
| POST | `/enrollments` | Allocate student to section | `enrollments:create` |
| PATCH | `/enrollments/{id}` | Change section, roll number | `enrollments:update` |
| POST | `/enrollments/bulk-allocate` | Auto-distribute unallocated students | `enrollments:create` |
| POST | `/enrollments/roll-numbers/generate?section_id=` | Generate roll numbers | `enrollments:update` |
| POST | `/promotions/preview` | Preview promotion for year to year | `promotions:run` |
| POST | `/promotions/execute` | Run promotion batch (promote/repeat per student) | `promotions:run` |

## 5. Teacher Management

| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/teachers?category=&grade_id=&specialization=` | List | `teachers:read` |
| POST | `/teachers` | Register teacher (creates staff + teacher records) | `teachers:create` |
| GET | `/teachers/{id}` | Profile with qualifications, assignments | `teachers:read` |
| PATCH | `/teachers/{id}` | Update | `teachers:update` |
| GET/POST | `/teachers/{id}/qualifications` | Qualifications | `teachers:read` / `teachers:update` |
| PUT | `/teachers/{id}/grades` | Set grade eligibility (grade-based teaching) | `teachers:update` |
| GET/PUT | `/teachers/{id}/specializations` | Specialist / consultant details | `teachers:read` / `teachers:update` |
| GET | `/teachers/{id}/workload?academic_year_id=` | Periods per week, sections handled | `teachers:read` |
| GET | `/teaching-assignments?section_id=&teacher_id=` | List | `teaching:read` |
| POST | `/teaching-assignments` | Assign teacher to section + subject (validates grade eligibility) | `teaching:assign` |
| DELETE | `/teaching-assignments/{id}` | Remove | `teaching:assign` |
| GET | `/specialists?specialization=` | Specialist and consultant directory | `teachers:read` |
| POST | `/consultant-sessions` | Schedule consultant visit | `teachers:update` |
| PATCH | `/consultant-sessions/{id}` | Complete/cancel, record fee | `teachers:update` |
| GET | `/teachers/me/classes?academic_year_id=` | Which classes I take: each item has section, grade, subject, periods per week and `is_coordinator` | teacher |
| GET | `/teachers/me/timetable?week=` | My weekly timetable, with today's periods and any substitutions marked | teacher |
| GET | `/teachers/me/coordinator-section` | The section I coordinate (students, today's attendance status, pending report card remarks), or 404 if none | class_coordinator |

## 6. Academic Management

### Attendance
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/attendance/sections/{section_id}?date=` | Roster with status for the day | `attendance:read` |
| POST | `/attendance/sections/{section_id}` | Submit whole-section attendance | `attendance:mark` (coordinator of that section) |
| PATCH | `/attendance/{record_id}` | Correct a record (audited after edit window) | `attendance:update` |
| GET | `/attendance/students/{student_id}?from=&to=` | Student history and percentage | `attendance:read` |
| GET | `/attendance/sections/{section_id}/summary?month=` | Monthly register | `attendance:read` |
| GET | `/attendance/reports/daily?date=` | School-wide summary, unmarked sections | `attendance:report` |
| GET | `/attendance/reports/defaulters?threshold=75` | Low attendance list | `attendance:report` |

Mark attendance body:
```json
{ "date": "2026-12-09",
  "records": [ { "enrollment_id": "uuid", "status": "present" },
               { "enrollment_id": "uuid", "status": "absent", "remarks": "Fever" } ] }
```
Side effect: absent students trigger guardian notifications (async).

### Timetable
| Method | Path | Description | Permission |
|---|---|---|---|
| GET/POST/PATCH | `/periods` | Bell schedule | `timetable:read` / `timetable:manage` |
| GET | `/timetable/sections/{section_id}` | Weekly timetable | `timetable:read` |
| PUT | `/timetable/sections/{section_id}` | Replace weekly timetable (validates teacher/section clashes) | `timetable:manage` |
| POST | `/timetable/entries` | Add single entry | `timetable:manage` |
| PATCH / DELETE | `/timetable/entries/{id}` | Edit / remove | `timetable:manage` |
| GET | `/timetable/teachers/{teacher_id}` | Teacher's weekly timetable | `timetable:read` |
| POST | `/timetable/substitutions` | Assign substitute for a day | `timetable:manage` |
| GET | `/timetable/free-teachers?date=&period_id=` | Available teachers | `timetable:read` |

### Examinations and marks
| Method | Path | Description | Permission |
|---|---|---|---|
| GET/POST/PATCH | `/exam-types` | Exam types | `exams:manage` |
| GET | `/exams?academic_year_id=&grade_id=&status=` | List exams | `exams:read` |
| POST | `/exams` | Create exam | `exams:create` |
| PATCH | `/exams/{id}` | Update | `exams:update` |
| PUT | `/exams/{id}/subjects` | Set subjects, dates, max marks | `exams:update` |
| GET | `/exams/{id}/schedule` | Exam timetable | `exams:read` |
| POST | `/exams/{id}/open-marks-entry` | Move to marks entry | `exams:update` |
| GET | `/exams/{id}/subjects/{exam_subject_id}/marks?section_id=` | Marks sheet | `marks:read` |
| PUT | `/exams/{id}/subjects/{exam_subject_id}/marks` | Bulk save marks | `marks:enter` (assigned teacher) |
| POST | `/exams/{id}/publish` | Publish results, lock marks | `exams:publish` |
| POST | `/exams/{id}/unlock` | Unlock after publish (audited) | `exams:unlock` |
| GET | `/exams/{id}/results?section_id=` | Section result sheet with ranks | `results:read` |
| GET | `/students/{id}/results?academic_year_id=` | Student results | `results:read` |
| GET/POST/PATCH | `/grading-schemes` | Grading schemes and bands | `grading:manage` |

### Report cards
| Method | Path | Description | Permission |
|---|---|---|---|
| POST | `/report-cards/generate` | Generate for section/term `{section_id, term_name}` (async) | `report_cards:generate` |
| GET | `/report-cards?section_id=&term_name=&status=` | List | `report_cards:read` |
| GET | `/report-cards/{id}` | Detail | `report_cards:read` |
| PATCH | `/report-cards/{id}` | Add remarks | `report_cards:update` |
| PUT | `/report-cards/{id}/co-scholastic` | Skills and behavior grades | `report_cards:update` |
| POST | `/report-cards/{id}/approve` | Principal approval | `report_cards:approve` |
| POST | `/report-cards/publish` | Publish batch to parents | `report_cards:publish` |
| GET | `/report-cards/{id}/pdf` | Download PDF | `report_cards:read` |

### Assignments and materials
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/assignments?section_id=&subject_id=&status=` | List | `assignments:read` |
| POST | `/assignments` | Create (with attachment) | `assignments:create` |
| PATCH / DELETE | `/assignments/{id}` | Edit / delete | `assignments:update` |
| POST | `/assignments/{id}/publish` | Publish (notifies parents) | `assignments:update` |
| GET | `/assignments/{id}/submissions` | Submission status per student | `assignments:read` |
| PUT | `/assignments/{id}/submissions` | Mark completion, feedback, marks | `assignments:grade` |
| POST | `/assignments/{id}/submit` | Parent uploads child's work | parent |
| GET | `/study-materials?grade_id=&subject_id=` | List | `materials:read` |
| POST | `/study-materials` | Upload | `materials:create` |
| PATCH / DELETE | `/study-materials/{id}` | Update / remove | `materials:update` |

## 7. Communication

| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/announcements?category=&status=` | List visible to user | authenticated |
| POST | `/announcements` | Create (audience: all, staff, parents, grade, section) | `announcements:create` |
| PATCH / DELETE | `/announcements/{id}` | Edit / archive | `announcements:update` |
| POST | `/announcements/{id}/publish` | Publish now or schedule `publish_at`. Every published announcement (including holiday and event ones) is delivered in-app and by email to the target audience. No SMS | `announcements:publish` |
| POST | `/announcements/{id}/read` | Mark read | authenticated |
| GET | `/announcements/{id}/stats` | Read counts | `announcements:read` |
| GET | `/messages/threads` | My threads | authenticated |
| POST | `/messages/threads` | Start thread `{student_id, teacher_id, subject, body}` | parent or teacher |
| GET | `/messages/threads/{id}` | Messages in thread | participant |
| POST | `/messages/threads/{id}/messages` | Send message | participant |
| POST | `/messages/threads/{id}/read` | Mark read | participant |
| POST | `/meetings` | Request parent-teacher meeting | parent |
| GET | `/meetings` | List mine | authenticated |
| PATCH | `/meetings/{id}` | Confirm, reschedule, decline, complete | teacher |
| GET | `/notifications?status=unread` | My notifications | authenticated |
| POST | `/notifications/{id}/read` | Mark read | authenticated |
| POST | `/notifications/read-all` | Mark all read | authenticated |
| GET / PUT | `/notifications/preferences` | Channel preferences | authenticated |
| POST | `/notifications/devices` | Register push token. **Future**: not in the first release (no push yet) | authenticated |
| GET | `/holidays?academic_year_id=` | Holiday list | authenticated |
| POST | `/holidays` | Declare holiday (optionally auto-announces) | `holidays:create` |
| PATCH / DELETE | `/holidays/{id}` | Edit / remove | `holidays:update` |
| GET | `/calendar?from=&to=` | Merged calendar: holidays, events, exams, PTMs | authenticated |
| POST / PATCH / DELETE | `/calendar/events` | School calendar events | `calendar:manage` |

## 8. Events and Sports

| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/activity-categories` | Sports, Science, Arts... | authenticated |
| GET | `/sports` | Sports catalogue | `activities:read` |
| POST / PATCH | `/sports` | Manage catalogue | `activities:manage` |
| GET | `/events?type=&category_id=&status=` | List events | `activities:read` |
| POST | `/events` | Create event (sports day, science day...) | `activities:create` |
| GET | `/events/{id}` | Detail with items, participants count | `activities:read` |
| PATCH | `/events/{id}` | Update, change status | `activities:update` |
| POST | `/events/{id}/sport-items` | Add race/game category | `activities:update` |
| POST | `/events/{id}/register` | Register students `{enrollment_ids, sport_item_id}` | `activities:register` |
| GET | `/events/{id}/participants` | Participants | `activities:read` |
| PUT | `/events/{id}/results` | Record positions and scores | `activities:update` |
| GET | `/events/{id}/leaderboard` | Winners | `activities:read` |
| GET/POST | `/events/{id}/science-projects` | Science Day projects | `activities:read` / `activities:register` |
| PATCH | `/science-projects/{id}` | Score, award | `activities:update` |
| GET | `/students/{id}/achievements` | Student achievements | `activities:read` |
| POST | `/students/{id}/achievements` | Add achievement | `activities:update` |
| GET | `/talent/sports?sport_id=&grade_id=&min_level=advanced` | Students who are good at sports | `activities:read` |
| PUT | `/students/{id}/talent-profiles/{sport_id}` | Coach assessment | `activities:update` |
| GET | `/students/{id}/fitness` / POST | Fitness records | `activities:read` / `activities:update` |

## 9. Finance

### Fee setup
| Method | Path | Description | Permission |
|---|---|---|---|
| GET/POST/PATCH | `/fees/categories` | Fee categories | `fees:read` / `fees:manage` |
| GET | `/fees/structures?academic_year_id=&grade_id=` | Fee structures | `fees:read` |
| POST | `/fees/structures` | Create with items | `fees:manage` |
| PUT | `/fees/structures/{id}` | Update items | `fees:manage` |
| POST | `/fees/structures/{id}/clone` | Copy to next year | `fees:manage` |
| GET/POST | `/fees/concessions` | Concessions | `fees:read` / `fees:manage` |
| POST | `/fees/assignments` | Assign structure and concession to enrollment | `fees:manage` |
| POST | `/fees/assignments/bulk` | Assign for whole grade | `fees:manage` |

### Invoices and collection
| Method | Path | Description | Permission |
|---|---|---|---|
| POST | `/fees/invoices/generate` | Generate invoices for period `{grade_id/section_id, billing_period}` | `fees:invoice` |
| GET | `/fees/invoices?status=&section_id=&student_id=` | List | `fees:read` (parents: own children) |
| GET | `/fees/invoices/{id}` | Detail | `fees:read` |
| POST | `/fees/invoices/{id}/cancel` | Cancel | `fees:invoice` |
| POST | `/fees/invoices/{id}/fine` | Add late fine | `fees:invoice` |
| POST | `/fees/payments` | Record offline payment (cash, cheque, UPI, bank). Returns payment and receipt | `fees:collect` |
| GET | `/fees/payments?from=&to=&mode=&collected_by=` | Collection register | `fees:read` |
| POST | `/fees/payments/{id}/reverse` | Reverse (bounced cheque, error) | `fees:reverse` |
| POST | `/fees/payments/{id}/refund` | Refund | `fees:refund` |
| GET | `/students/{id}/fees` | Student ledger: invoices, payments, balance | `fees:read` |
| GET | `/fees/pending?grade_id=&section_id=&min_days_overdue=` | Pending payments | `fees:read` |
| POST | `/fees/pending/remind` | Send pending-fee reminders to selected guardians by SMS, in-app and email. This is the only action that sends SMS | `fees:remind` |

Record payment:
```json
{ "invoice_id": "uuid", "amount": 5000.00, "payment_date": "2026-12-09",
  "payment_mode": "upi", "reference_number": "UTR123456", "remarks": "" }
```

### Receipts
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/receipts?from=&to=&student_id=` | List | `receipts:read` |
| GET | `/receipts/{id}` | Detail | `receipts:read` |
| GET | `/receipts/{id}/pdf` | Printable PDF | `receipts:read` |
| POST | `/receipts/{id}/void` | Void with reason (audited) | `receipts:void` |
| POST | `/receipts/{id}/resend` | Email/notify guardian | `receipts:read` |

### Expenses
| Method | Path | Description | Permission |
|---|---|---|---|
| GET/POST/PATCH | `/expenses/categories` | Categories | `expenses:read` / `expenses:manage` |
| GET/POST/PATCH | `/vendors` | Vendors | `expenses:read` / `expenses:manage` |
| GET | `/expenses?category_id=&from=&to=&status=` | List | `expenses:read` |
| POST | `/expenses` | Record expense with bill upload | `expenses:create` |
| PATCH | `/expenses/{id}` | Edit (before approval) | `expenses:update` |
| POST | `/expenses/{id}/approve` / `/reject` | Approval | `expenses:approve` |
| GET/PUT | `/budgets?academic_year_id=` | Budget per category | `expenses:manage` |

### Financial reports
All support `?format=json|csv|pdf`.
| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/reports/finance/collection-summary?from=&to=` | Daily/monthly collection by mode | `reports:view_financial` |
| GET | `/reports/finance/outstanding` | Dues ageing (0-30, 31-60, 60+) | `reports:view_financial` |
| GET | `/reports/finance/income-expense?year=` | Monthly income vs expense | `reports:view_financial` |
| GET | `/reports/finance/grade-wise` | Collection and dues by grade | `reports:view_financial` |
| GET | `/reports/finance/budget-vs-actual` | Budget tracking | `reports:view_financial` |
| GET | `/reports/finance/day-book?date=` | End-of-day cash book | `reports:view_financial` |

## 10. Dashboards and General Reports

| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/dashboard/admin` | Strength, attendance today, fees collected, pending, upcoming events | `dashboard:admin` |
| GET | `/dashboard/teacher` | Today's classes, unmarked attendance, pending marks | teacher |
| GET | `/dashboard/parent` | Children overview: attendance, latest marks, dues, announcements | parent |
| GET | `/reports/students/strength` | Grade/section strength | `reports:view` |
| GET | `/reports/academics/class-performance?exam_id=` | Class averages, pass %, distribution | `reports:view` |
| POST | `/files/upload` | Generic upload returning file URL | authenticated |
| GET | `/files/{id}/download-url` | Pre-signed URL | authenticated |

## 11. AI Insights and Assistant

| Method | Path | Description | Permission |
|---|---|---|---|
| GET | `/ai/insights?type=&subject_type=&severity=&status=` | Generated insights | `ai:read` |
| GET | `/ai/insights/{id}` | Detail with supporting data | `ai:read` |
| PATCH | `/ai/insights/{id}` | Mark reviewed / dismissed | `ai:review` |
| GET | `/ai/students/{id}/performance` | Student trend, strengths, weak subjects, narrative | `ai:read` (scoped) |
| GET | `/ai/attendance/predictions?section_id=&risk_level=high` | Students at risk of absenteeism | `ai:read` |
| GET | `/ai/students/{id}/attendance-prediction` | Single student prediction and factors | `ai:read` (scoped) |
| POST | `/ai/attendance/predictions/run` | Trigger prediction run (normally nightly) | `ai:manage` |
| GET | `/ai/academics/analysis?exam_id=&section_id=` | Subject/section comparison with narrative | `ai:read` |
| GET | `/ai/finance/insights` | Collection trends, overdue risks, expense anomalies, forecast | `ai:finance` |
| POST | `/ai/assistant/chat` | Ask a question (streams response via SSE) | `ai:chat` |
| GET | `/ai/assistant/conversations` | My conversations | `ai:chat` |
| GET | `/ai/assistant/conversations/{id}` | Conversation history | `ai:chat` |
| DELETE | `/ai/assistant/conversations/{id}` | Delete | `ai:chat` |

Assistant request:
```json
{ "conversation_id": null, "message": "Which students in Grade 3 had attendance below 75% this month?" }
```
Behavior: the assistant calls internal tools with the caller's permissions. A parent asking this gets only their own child's data. Responses include `sources` listing which data was used.

## 12. Webhooks and Background Jobs (internal)

| Job | Schedule |
|---|---|
| Absence notifications | On attendance submit |
| Scheduled announcements | Every minute |
| Overdue status update, pending-fee reminders (SMS + in-app + email) | Daily 07:00 |
| Attendance risk prediction | Nightly 02:00 |
| AI insight generation | Weekly, plus after exam publish |
| Report card PDF generation | On demand |
| Backups | Nightly |

## 13. Rate Limits

| Scope | Limit |
|---|---|
| `/auth/*` | 10 per minute per IP |
| AI endpoints | 30 per minute per user |
| Other | 300 per minute per user |

## 14. Versioning

Breaking changes go to `/api/v2`. Additive changes (new fields/endpoints) stay in `/api/v1`.
