# School Management System - Database Design

PostgreSQL 15+. Single school. Primary school (LKG to Grade 5). No streams.

## 1. Conventions

- Table names: plural snake_case. Primary key `id` (UUID, `gen_random_uuid()`), except lookup tables noted.
- Every table has `created_at timestamptz default now()` and `updated_at timestamptz`. Omitted below for brevity.
- Soft delete (`deleted_at timestamptz null`) on: `users`, `staff`, `students`, `guardians`.
- Money: `NUMERIC(12,2)`. Percentages: `NUMERIC(5,2)`.
- Enums are implemented as `VARCHAR` with `CHECK` constraints (easier to migrate than native enums). Allowed values are listed in the column notes.
- Foreign keys use `ON DELETE RESTRICT` unless stated.
- `PK` = primary key, `FK` = foreign key, `UQ` = unique, `NN` = not null.

## 2. Entity Relationship Overview

```mermaid
erDiagram
    academic_years ||--o{ sections : has
    grades ||--o{ sections : has
    sections ||--o{ enrollments : contains
    students ||--o{ enrollments : has
    students ||--o{ student_guardians : has
    guardians ||--o{ student_guardians : has
    users ||--o| staff : is
    users ||--o| guardians : is
    staff ||--o| teachers : is
    teachers ||--o{ teaching_assignments : has
    sections ||--o{ teaching_assignments : has
    subjects ||--o{ teaching_assignments : has
    enrollments ||--o{ attendance_records : has
    exams ||--o{ exam_subjects : has
    exam_subjects ||--o{ exam_marks : has
    enrollments ||--o{ exam_marks : has
    enrollments ||--o{ report_cards : has
    enrollments ||--o{ fee_invoices : billed
    fee_invoices ||--o{ fee_payments : paid_by
    fee_payments ||--|| receipts : issues
    events ||--o{ event_participants : has
    students ||--o{ student_achievements : earns
    users ||--o{ notifications : receives
```

## 3. Administration Module

### school_profile (single row)
| Column | Type | Notes |
|---|---|---|
| id | smallint PK | always 1 (CHECK id = 1) |
| name | varchar(200) NN | |
| code | varchar(30) UQ | |
| address_line1, address_line2, city, state, postal_code, country | varchar | |
| phone, email, website | varchar | |
| logo_url | text | |
| affiliation_board | varchar(100) | e.g. CBSE, State Board |
| affiliation_number | varchar(50) | |
| principal_name | varchar(150) | |
| timezone | varchar(60) NN default 'Asia/Kolkata' | |
| currency | varchar(3) NN default 'INR' | |
| receipt_prefix | varchar(10) default 'RCP' | |
| admission_prefix | varchar(10) default 'ADM' | |

### academic_years
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| name | varchar(20) NN UQ | e.g. "2026-27" |
| start_date, end_date | date NN | CHECK end > start |
| is_current | boolean NN default false | partial unique index: only one `true` |
| status | varchar(15) | `upcoming`, `active`, `closed` |

### grades
Seven fixed rows, ordered.
| Column | Type | Notes |
|---|---|---|
| id | smallint PK | |
| name | varchar(20) UQ NN | LKG, UKG, Grade 1 ... Grade 5 |
| level_order | smallint UQ NN | 1 to 7. Used for promotion (next = order + 1) |
| min_age_years | numeric(3,1) | admission guidance |

### sections
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK academic_years NN | |
| grade_id | FK grades NN | |
| name | varchar(10) NN | A, B, C |
| capacity | smallint NN default 30 | |
| coordinator_teacher_id | FK teachers null | the class coordinator: one teacher per section |
| room | varchar(30) | |
| UQ | (academic_year_id, grade_id, name) | |

A teacher may coordinate at most one section per academic year: partial unique index on `(academic_year_id, coordinator_teacher_id) WHERE coordinator_teacher_id IS NOT NULL`. The coordinator must be an eligible teacher for the section's grade (checked in the service).

### subjects
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| code | varchar(20) UQ NN | |
| name | varchar(100) NN | Urdu, Tamil, English, EVS, Maths, Science, Moral Instruction / Humanity |
| subject_type | varchar(15) NN | `core`, `language`, `activity`, `co_scholastic` |
| is_graded | boolean default true | false for pure activity subjects |

Initial subjects: Urdu (`language`), Tamil (`language`), English (`language`), EVS, Maths, Science, Moral Instruction / Humanity (all `core`). All are graded with marks. Hindi is not included now; it can be added later as a new row plus `grade_subjects` mappings, with no schema change. Moral Instruction / Humanity is one subject. Every student takes both Urdu and Tamil, so there is no per-student language choice table.

Subjects by grade (seeded into `grade_subjects`, editable by admin):
| Grades | Subjects |
|---|---|
| LKG, UKG | Urdu, Tamil, English, Maths, EVS, Moral Instruction / Humanity (no Science) |
| Grade 1 to 5 | All seven: Urdu, Tamil, English, Maths, EVS, Science, Moral Instruction / Humanity (assumed, please confirm) |

### grade_subjects
Which subjects are taught in which grade.
| Column | Type | Notes |
|---|---|---|
| grade_id | FK NN | |
| subject_id | FK NN | |
| periods_per_week | smallint | |
| max_marks | smallint | default max for exams |
| PK | (grade_id, subject_id) | |

### departments
| id, name, head_staff_id FK null |

### staff
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | FK users UQ null | |
| employee_code | varchar(30) UQ NN | |
| first_name, last_name | varchar(80) NN | |
| gender | varchar(10) | |
| date_of_birth | date | |
| phone | varchar(20) NN | |
| email | varchar(150) | |
| address | text | |
| staff_type | varchar(20) NN | `teaching`, `non_teaching`, `admin`, `support` |
| designation | varchar(100) | |
| department_id | FK null | |
| employment_type | varchar(20) NN | `full_time`, `part_time`, `visiting_consultant`, `contract` |
| joining_date | date NN | |
| leaving_date | date | |
| salary | numeric(12,2) | optional |
| emergency_contact_name, emergency_contact_phone | varchar | |
| status | varchar(15) | `active`, `on_leave`, `resigned` |
| photo_url | text | |
| deleted_at | timestamptz | |

### users
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| email | citext UQ null | |
| phone | varchar(20) UQ null | CHECK at least one of email/phone |
| password_hash | text NN | Argon2 |
| full_name | varchar(150) NN | |
| user_type | varchar(15) NN | `staff`, `guardian` |
| is_active | boolean default true | |
| last_login_at | timestamptz | |
| failed_login_count | smallint default 0 | |
| locked_until | timestamptz | |
| must_change_password | boolean default false | |
| deleted_at | timestamptz | |

### roles
| id smallint PK, name varchar(50) UQ, description, is_system boolean |

### permissions
| id smallint PK, code varchar(80) UQ (e.g. `students:read`), module varchar(30), description |

### role_permissions
| role_id FK, permission_id FK, PK (role_id, permission_id) |

### user_roles
| user_id FK, role_id FK, PK (user_id, role_id) |

### refresh_tokens
| id, user_id FK, token_hash UQ, expires_at, revoked_at, user_agent, ip |

### password_reset_tokens
| id, user_id FK, token_hash, expires_at, used_at |

### audit_logs
| Column | Type | Notes |
|---|---|---|
| id | bigserial PK | |
| user_id | FK null | |
| action | varchar(20) | `create`, `update`, `delete`, `login`, `export` |
| entity_type | varchar(60) | |
| entity_id | text | |
| before_data, after_data | jsonb | |
| ip_address | inet | |
| created_at | timestamptz | indexed |

## 4. Student Management Module

### students
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| admission_number | varchar(30) UQ NN | generated from `admission_prefix` |
| first_name, middle_name, last_name | varchar(80) | first and last NN |
| gender | varchar(10) NN | `male`, `female`, `other` |
| date_of_birth | date NN | |
| blood_group | varchar(5) | |
| religion, community, nationality | varchar(50) | |
| mother_tongue | varchar(50) | |
| aadhaar_number | varchar(255) | **encrypted at application level**, optional |
| address_line1, address_line2, city, state, postal_code | varchar | |
| photo_url | text | |
| medical_conditions | text | |
| allergies | text | |
| special_needs | text | |
| emergency_contact_name, emergency_contact_phone | varchar | |
| transport_required | boolean default false | |
| admission_date | date NN | |
| status | varchar(15) NN | `active`, `transferred`, `graduated`, `withdrawn`, `inactive` |
| deleted_at | timestamptz | |

### admission_applications
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| application_number | varchar(30) UQ | |
| academic_year_id | FK NN | target year |
| applying_grade_id | FK NN | |
| child_first_name, child_last_name | varchar NN | |
| child_gender, child_dob | | |
| guardian_name, guardian_phone, guardian_email, guardian_relation | | |
| address | text | |
| previous_school | varchar(200) | |
| status | varchar(20) NN | `submitted`, `under_review`, `interview_scheduled`, `approved`, `rejected`, `waitlisted`, `admitted` |
| interview_date | timestamptz | |
| decision_notes | text | |
| decided_by | FK users null | |
| student_id | FK students null | set on admission |
| application_fee_paid | boolean default false | |

### guardians
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | FK users UQ null | login account |
| first_name, last_name | varchar NN | |
| phone | varchar(20) NN | |
| alternate_phone | varchar(20) | |
| email | varchar(150) | |
| occupation | varchar(100) | |
| annual_income | numeric(12,2) | optional |
| address | text | |
| deleted_at | timestamptz | |

### student_guardians
| Column | Type | Notes |
|---|---|---|
| student_id | FK NN | |
| guardian_id | FK NN | |
| relationship | varchar(20) NN | `mother`, `father`, `guardian`, `grandparent`, `other` |
| is_primary | boolean default false | main contact |
| is_emergency_contact | boolean default false | |
| can_pickup | boolean default true | |
| has_fee_responsibility | boolean default false | |
| PK | (student_id, guardian_id) | |

### student_documents
| id, student_id FK, doc_type (`birth_certificate`, `transfer_certificate`, `photo`, `address_proof`, `medical`, `other`), file_url, uploaded_by, verified boolean |

### previous_schools
| id, student_id FK, school_name, last_grade, from_year, to_year, tc_number, remarks |

### enrollments (class allocation + academic history)
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| student_id | FK NN | |
| academic_year_id | FK NN | |
| section_id | FK NN | |
| roll_number | smallint | |
| enrolled_on | date NN | |
| status | varchar(15) NN | `active`, `promoted`, `repeated`, `transferred`, `withdrawn` |
| outcome_notes | text | |
| promoted_to_enrollment_id | FK enrollments null | |
| UQ | (student_id, academic_year_id) | one class per year |
| UQ | (section_id, roll_number) | |

`academic history` = all rows of `enrollments` for a student, joined to `report_cards` and `exam_marks`.

### student_house_assignments (optional)
| student_id, academic_year_id, house_name |

## 5. Teacher Management Module

### teachers
Extends `staff` (teaching staff only).
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| staff_id | FK staff UQ NN | |
| teacher_category | varchar(20) NN | `subject_teacher`, `specialist`, `consultant`. Class coordinator is not a category: it is set per section in `sections.coordinator_teacher_id`, so any teacher can be assigned as coordinator. |
| highest_qualification | varchar(100) | |
| experience_years | numeric(4,1) | |
| bio | text | |
| max_periods_per_week | smallint | workload cap |

### teacher_qualifications
| id, teacher_id FK, degree, institution, year, certificate_url |

### teacher_grade_eligibility (grade-based teaching)
Which grades a teacher is qualified/assigned to teach.
| teacher_id FK, grade_id FK, PK (teacher_id, grade_id), is_primary boolean |

### teacher_specializations
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| teacher_id | FK NN | |
| specialization | varchar(100) NN | Free-text specialist areas such as Art, Music, Dance, PE/Sports coaching, Counselling, Special Education. These are not graded subjects (the subject list is in `subjects`); they cover specialists and visiting consultants. |
| subject_id | FK null | linked subject if applicable |
| is_consultant | boolean default false | visiting expert |
| consultant_fee_per_session | numeric(10,2) | |
| available_days | varchar(30)[] | |

### teaching_assignments
Who teaches which subject to which section in a year.
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK NN | |
| section_id | FK NN | |
| subject_id | FK NN | |
| teacher_id | FK NN | |
| UQ | (section_id, subject_id) | one teacher per subject per section |

Validation in service: teacher must have grade eligibility for the section's grade.

**Teacher login view** (no extra tables needed):
- Classes the teacher takes = distinct `(section, subject)` from `teaching_assignments` where `teacher_id` = me, plus sections where `coordinator_teacher_id` = me.
- Timetable = `timetable_entries` where `teacher_id` = me (with `timetable_substitutions` for the day).
- Coordinator flag = `sections.coordinator_teacher_id = me`.

### consultant_sessions
Tracks visiting consultant/specialist visits (for pay and records).
| id, teacher_id FK, section_id FK null, session_date, start_time, end_time, topic, fee numeric(10,2), status (`scheduled`, `completed`, `cancelled`), notes |

### staff_leaves
| id, staff_id FK, leave_type, from_date, to_date, reason, status (`pending`, `approved`, `rejected`), approved_by |

### staff_attendance
| id, staff_id FK, attendance_date, status (`present`, `absent`, `half_day`, `leave`), check_in, check_out, UQ (staff_id, attendance_date) |

## 6. Academic Management Module

### Attendance

#### attendance_records
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| enrollment_id | FK NN | |
| attendance_date | date NN | |
| status | varchar(15) NN | `present`, `absent`, `late`, `half_day`, `excused` |
| remarks | varchar(255) | |
| marked_by | FK users NN | |
| marked_at | timestamptz | |
| UQ | (enrollment_id, attendance_date) | |

Indexes: `(attendance_date)`, `(enrollment_id, attendance_date)`.

#### attendance_submissions
Tracks that a section's attendance was completed for a day.
| id, section_id FK, attendance_date, submitted_by, submitted_at, UQ (section_id, attendance_date) |

### Timetable

#### periods (bell schedule)
| id smallint PK, name (Period 1, Lunch), start_time, end_time, period_type (`class`, `break`, `lunch`, `assembly`), sort_order |

#### timetable_entries
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK NN | |
| section_id | FK NN | |
| day_of_week | smallint NN | 1 (Mon) to 6 (Sat) |
| period_id | FK NN | |
| subject_id | FK NN | |
| teacher_id | FK NN | |
| room | varchar(30) | |
| UQ | (section_id, day_of_week, period_id) | no double-booking a section |
| UQ | (teacher_id, day_of_week, period_id, academic_year_id) | no double-booking a teacher |

#### timetable_substitutions
| id, timetable_entry_id FK, substitution_date, substitute_teacher_id FK, reason |

### Examinations, Marks and Grades

#### exam_types
| id, name (Unit Test, Term 1, Term 2, Final), weightage numeric(5,2), sort_order |

#### exams
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK NN | |
| exam_type_id | FK NN | |
| grade_id | FK NN | exam applies to a grade |
| name | varchar(100) NN | |
| start_date, end_date | date | |
| grading_scheme_id | FK NN | |
| status | varchar(15) NN | `draft`, `scheduled`, `ongoing`, `marks_entry`, `published` |
| published_at | timestamptz | marks locked on publish |

#### exam_subjects
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| exam_id | FK NN | |
| subject_id | FK NN | |
| exam_date | date | |
| start_time, end_time | time | |
| max_marks | numeric(5,2) NN | |
| pass_marks | numeric(5,2) | |
| UQ | (exam_id, subject_id) | |

#### exam_marks
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| exam_subject_id | FK NN | |
| enrollment_id | FK NN | |
| marks_obtained | numeric(5,2) null | null with `is_absent` true |
| is_absent | boolean default false | |
| grade_code | varchar(5) | computed from scheme |
| remark | text | optional subject teacher remark |
| entered_by | FK users | |
| UQ | (exam_subject_id, enrollment_id) | |

#### grading_schemes
| id, name, is_default |

One marks-based scheme is used for all grades, LKG to Grade 5. A second scheme can still be created later if the school changes its grading.

#### grading_scheme_bands
| id, grading_scheme_id FK, grade_code (e.g. A1, A2, B1, B2, C, D, E), min_percent, max_percent, grade_point numeric(3,1), description |

### Report Cards

#### report_cards
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| enrollment_id | FK NN | |
| term_name | varchar(50) NN | e.g. "Term 1", "Annual" |
| total_marks, marks_obtained | numeric(7,2) | |
| percentage | numeric(5,2) | |
| overall_grade | varchar(10) | |
| rank_in_section | smallint | optional |
| attendance_days_present, attendance_days_total | smallint | snapshot |
| coordinator_remarks | text | entered by the section's class coordinator |
| principal_remarks | text | |
| result | varchar(15) | `promoted`, `retained`, `pending` |
| status | varchar(15) NN | `draft`, `approved`, `published` |
| pdf_url | text | generated file |
| published_at | timestamptz | |
| UQ | (enrollment_id, term_name) | |

#### report_card_items
| id, report_card_id FK, subject_id FK, marks_obtained, max_marks, grade_code, remark | (snapshot of marks per subject) |

#### co_scholastic_assessments
For skills, behavior, art, sports (suitable for LKG to Grade 5).
| id, enrollment_id FK, term_name, area (`discipline`, `participation`, `creativity`, `social_skills`, `physical_fitness`, `art`, `music`), grade_code, remark, assessed_by, UQ (enrollment_id, term_name, area) |

### Assignments and Study Materials

#### assignments
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK NN | |
| section_id | FK NN | |
| subject_id | FK NN | |
| teacher_id | FK NN | |
| title | varchar(200) NN | |
| description | text | |
| assigned_date | date NN | |
| due_date | date NN | |
| max_marks | numeric(5,2) | optional |
| attachment_url | text | |
| status | varchar(15) | `draft`, `published`, `closed` |

#### assignment_submissions
Primary school: mostly completion tracking, optionally with parent uploads.
| id, assignment_id FK, enrollment_id FK, status (`pending`, `submitted`, `late`, `checked`), submitted_at, file_url, marks_obtained, teacher_feedback, UQ (assignment_id, enrollment_id) |

#### study_materials
| id, academic_year_id FK, grade_id FK, section_id FK null, subject_id FK, title, description, material_type (`pdf`, `video`, `link`, `image`, `worksheet`), file_url, external_url, uploaded_by FK, is_published |

## 7. Communication Management Module

### announcements
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| title | varchar(200) NN | |
| body | text NN | |
| category | varchar(20) | `general`, `academic`, `holiday`, `event`, `emergency`, `fee` |
| priority | varchar(10) | `normal`, `high`, `urgent` |
| audience_type | varchar(15) NN | `all`, `staff`, `parents`, `grade`, `section` |
| attachment_url | text | |
| publish_at | timestamptz | scheduled publishing |
| expires_at | timestamptz | |
| status | varchar(15) | `draft`, `published`, `archived` |
| created_by | FK users NN | |

### announcement_targets
| announcement_id FK, grade_id FK null, section_id FK null |

### announcement_reads
| announcement_id, user_id, read_at, PK (announcement_id, user_id) |

### message_threads (parent-teacher communication)
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| student_id | FK NN | thread is about a child |
| guardian_id | FK NN | |
| teacher_id | FK NN | |
| subject | varchar(200) | |
| status | varchar(10) | `open`, `closed` |
| UQ | (student_id, guardian_id, teacher_id) | |

### messages
| id, thread_id FK, sender_user_id FK, body text, attachment_url, sent_at, read_at |

### meeting_requests (parent-teacher meetings)
| id, student_id FK, guardian_id FK, teacher_id FK, requested_slot timestamptz, confirmed_slot timestamptz, mode (`in_person`, `phone`, `video`), purpose, status (`requested`, `confirmed`, `declined`, `completed`), notes |

### notifications
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | FK NN | recipient |
| type | varchar(30) NN | `absence`, `announcement`, `fee_due`, `receipt`, `report_card`, `message`, `holiday`, `event`, `ai_alert` |
| title | varchar(200) | |
| body | text | |
| payload | jsonb | link/deep-link data |
| channel | varchar(10) | `in_app`, `email`, `sms`. SMS is used only for `fee_due` (pending fees). No WhatsApp. `push` can be added later. |
| status | varchar(10) | `queued`, `sent`, `failed`, `read` |
| sent_at, read_at | timestamptz | |

Index: `(user_id, status, created_at desc)`.

### notification_preferences
| user_id FK, notification_type, channel, enabled boolean, PK (user_id, notification_type, channel) |

### device_tokens (future, for Flutter push)
Not used in the first release because push is out of scope. Create this table only when push notifications are added.
| id, user_id FK, token, platform (`android`, `ios`, `web`), last_seen_at |

### holidays
| id, academic_year_id FK, name, start_date, end_date, holiday_type (`public`, `school`, `exam_break`, `vacation`), description, announcement_id FK null |

### calendar_events
General school calendar (PTM, annual day, etc.). Sports/science events live in `activity_events` and are mirrored here through `calendar_entries` view.
| id, academic_year_id FK, title, description, event_type, start_at, end_at, location, audience_type, grade_id null, section_id null, created_by |

## 8. Event and Sports Management Module

### activity_categories
| id smallint, name (Sports, Science, Arts, Cultural, Academic Competition), code |

### activity_events
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK NN | |
| category_id | FK NN | |
| event_type | varchar(30) NN | `sports_day`, `tournament`, `science_day`, `science_fair`, `annual_day`, `competition`, `field_trip` |
| title | varchar(200) NN | |
| description | text | |
| start_at, end_at | timestamptz | |
| venue | varchar(150) | |
| eligible_grade_ids | smallint[] | |
| coordinator_id | FK teachers | |
| registration_deadline | date | |
| status | varchar(15) | `planned`, `open`, `ongoing`, `completed`, `cancelled` |

### sports (catalogue)
| id, name (Running, Football, Kho-Kho, Relay, Long Jump, Swimming), sport_type (`individual`, `team`), min_grade_id, max_grade_id |

### event_sport_items
Individual items inside an event (e.g. "100m dash, Grade 3 boys").
| id, event_id FK, sport_id FK, grade_id FK, gender_category (`boys`, `girls`, `mixed`), max_participants |

### event_participants
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| event_id | FK NN | |
| sport_item_id | FK null | |
| enrollment_id | FK NN | |
| role | varchar(20) | `participant`, `team_captain`, `volunteer` |
| team_name | varchar(100) | |
| result_position | smallint | 1, 2, 3 |
| score | numeric(8,2) | time/points |
| parental_consent | boolean default false | |
| UQ | (event_id, sport_item_id, enrollment_id) | |

### science_projects
For Science Day.
| id, event_id FK, title, description, category (`working_model`, `chart`, `experiment`, `presentation`), team (via `science_project_members`), guide_teacher_id FK, score, award, media_url |

### science_project_members
| project_id FK, enrollment_id FK, PK both |

### student_achievements
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| student_id | FK NN | |
| academic_year_id | FK NN | |
| event_id | FK null | |
| category_id | FK NN | |
| title | varchar(200) NN | |
| level | varchar(15) | `class`, `school`, `inter_school`, `district`, `state`, `national` |
| position | varchar(30) | Winner, Runner-up, Participation |
| certificate_url | text | |
| achieved_on | date | |

### student_talent_profiles (students good at sports)
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| student_id | FK NN | |
| academic_year_id | FK NN | |
| sport_id | FK NN | |
| skill_level | varchar(15) | `beginner`, `intermediate`, `advanced`, `talented` |
| rating | smallint | 1 to 10 coach rating |
| strengths | text | |
| recommended_for_training | boolean default false | |
| coach_notes | text | |
| assessed_by | FK teachers | |
| UQ | (student_id, academic_year_id, sport_id) | |

"Students who are good at sports" = query on `student_talent_profiles` (skill_level in `advanced`/`talented`) plus top results in `event_participants` and `student_achievements`.

### fitness_records (optional)
| id, enrollment_id FK, recorded_on, height_cm, weight_kg, endurance_score, flexibility_score, notes |

## 9. Finance Management Module

### fee_categories
| id, name (Tuition, Admission, Annual, Books, Uniform, Activity, Exam), is_recurring boolean, is_refundable boolean |

### fee_structures
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK NN | |
| grade_id | FK NN | |
| name | varchar(100) | |
| UQ | (academic_year_id, grade_id) | |

### fee_structure_items
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| fee_structure_id | FK NN | |
| fee_category_id | FK NN | |
| amount | numeric(12,2) NN | |
| frequency | varchar(15) NN | `one_time`, `monthly`, `quarterly`, `half_yearly`, `annual` |
| due_day | smallint | day of month for recurring |
| due_date | date | for one-time |

### fee_concessions
| id, name (Sibling, Staff Ward, Scholarship, Merit), concession_type (`percent`, `fixed`), value numeric(12,2), applies_to_category_id FK null |

### student_fee_assignments
| id, enrollment_id FK UQ-per-year, fee_structure_id FK, concession_id FK null, concession_amount numeric(12,2), concession_reason, approved_by FK users, status (`active`, `cancelled`) |

### fee_invoices
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| invoice_number | varchar(30) UQ NN | |
| enrollment_id | FK NN | |
| billing_period | varchar(20) | e.g. "2026-07", "Term 1" |
| issue_date | date NN | |
| due_date | date NN | |
| subtotal | numeric(12,2) NN | |
| concession_total | numeric(12,2) default 0 | |
| fine_amount | numeric(12,2) default 0 | late fee |
| total_amount | numeric(12,2) NN | |
| paid_amount | numeric(12,2) default 0 | maintained by service |
| balance | numeric(12,2) | generated: total - paid |
| status | varchar(15) NN | `pending`, `partial`, `paid`, `overdue`, `cancelled` |

Indexes: `(enrollment_id)`, `(status, due_date)`.

### fee_invoice_items
| id, invoice_id FK, fee_category_id FK, description, amount numeric(12,2) |

### fee_payments (offline collection)
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| invoice_id | FK NN | |
| amount | numeric(12,2) NN CHECK > 0 | |
| payment_date | date NN | |
| payment_mode | varchar(15) NN | `cash`, `cheque`, `upi`, `bank_transfer`, `card_pos`, `dd` |
| reference_number | varchar(60) | cheque no / UTR / txn id |
| bank_name | varchar(100) | |
| paid_by_guardian_id | FK null | |
| collected_by | FK users NN | |
| status | varchar(15) | `received`, `cleared`, `bounced`, `reversed` |
| remarks | text | |
| idempotency_key | varchar(64) UQ | |

### receipts
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| receipt_number | varchar(30) UQ NN | sequential, gap-free via DB sequence |
| payment_id | FK UQ NN | one receipt per payment |
| issued_on | timestamptz NN | |
| pdf_url | text | |
| is_void | boolean default false | |
| void_reason | text | |

Receipts are immutable. Corrections: void and reissue, with an audit log entry.

### fee_refunds
| id, payment_id FK, amount, reason, refunded_on, mode, approved_by, status |

### vendors
| id, name, contact_person, phone, email, address, gstin |

### expense_categories
| id, name (Salaries, Utilities, Maintenance, Stationery, Events, Sports Equipment, Lab Supplies, Transport), parent_id FK null |

### expenses
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| academic_year_id | FK NN | |
| category_id | FK NN | |
| vendor_id | FK null | |
| expense_date | date NN | |
| amount | numeric(12,2) NN CHECK > 0 | |
| description | text | |
| payment_mode | varchar(15) | |
| reference_number | varchar(60) | |
| bill_url | text | |
| event_id | FK activity_events null | link event spend |
| status | varchar(15) | `pending_approval`, `approved`, `paid`, `rejected` |
| submitted_by, approved_by | FK users | |

### budgets
| id, academic_year_id FK, category_id FK, planned_amount numeric(12,2), UQ (academic_year_id, category_id) |

### payroll_records (optional, phase 2)
| id, staff_id FK, month, gross, deductions, net, paid_on, status |

### Financial reports
Implemented as SQL views / materialized views (no extra storage tables):
- `v_fee_collection_daily` (date, mode, total)
- `v_outstanding_dues` (enrollment, grade, section, balance, days_overdue)
- `v_income_expense_monthly` (month, income, expense, net)
- `v_collection_by_grade`

## 10. AI Insights Module

### ai_insights
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| insight_type | varchar(30) NN | `student_performance`, `attendance_risk`, `class_analysis`, `financial` |
| subject_type | varchar(15) | `student`, `section`, `grade`, `school` |
| subject_id | uuid null | |
| academic_year_id | FK | |
| severity | varchar(10) | `info`, `watch`, `alert` |
| summary | text NN | narrative |
| data | jsonb | metrics behind it |
| generated_at | timestamptz | |
| model_version | varchar(50) | |
| reviewed_by | FK users null | |
| status | varchar(15) | `new`, `reviewed`, `dismissed` |

### attendance_predictions
| id, enrollment_id FK, prediction_date, horizon_days smallint, absence_risk_score numeric(4,3), risk_level (`low`, `medium`, `high`), top_factors jsonb, model_version, UQ (enrollment_id, prediction_date) |

### ml_model_runs
| id, model_name, version, trained_at, metrics jsonb, training_rows, status |

### ai_conversations
| id, user_id FK, title, created_at |

### ai_messages
| id, conversation_id FK, role (`user`, `assistant`, `tool`), content text, tool_name, tool_args jsonb, created_at |

## 11. Seed Data

- Grades: LKG, UKG, Grade 1 to 5.
- Roles: super_admin, principal, admin_staff, accountant, teacher, class_coordinator (assigned automatically from `sections.coordinator_teacher_id`), specialist, parent.
- Permission codes per module and action.
- Subjects: Urdu, Tamil, English, EVS, Maths, Science, Moral Instruction / Humanity (Hindi later).
- One default marks-based grading scheme for all grades.
- Fee categories, expense categories, activity categories, default exam types.

## 12. Indexing and Integrity Notes

- Partial unique index on `academic_years(is_current) WHERE is_current`.
- Composite indexes on attendance, enrollments (`section_id, academic_year_id`), invoices (`status, due_date`), notifications (`user_id, status`).
- Trigger or service-level guard: `exam_marks` immutable when exam `status = 'published'`.
- DB sequences for `receipt_number`, `invoice_number`, `admission_number`.
- `CHECK` constraints on dates, amounts and enumerated values.
- Backups: nightly full + WAL archiving. Migrations through Alembic only.
