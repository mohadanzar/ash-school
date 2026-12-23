# Build conventions (read before writing code)

Design docs: `docs/Architecture.md`, `docs/Database.md`, `docs/API.md`, `docs/Task.md`. The API contract
(paths, permissions, behaviour) is `docs/API.md`; follow it. Models already exist for every table
(`app/modules/*/models.py`) and the database schema is created from them. Do not rename columns.

## Layout
- Each module exposes `router = APIRouter(tags=[...])` in `app/modules/<module>/router.py` (no prefix;
  paths exactly as in API.md; `app/main.py` mounts them under `/api/v1`). You may split into several files and
  combine them with `router.include_router(...)` inside router.py. Put request/response schemas, helper
  services and jobs in the same module package.
- Backend root: `/home/claude/school-erp/backend`. Python venv: `.venv/bin/python`.
- No ORM `relationship()`s exist. Use explicit joins/queries and return plain dicts (FastAPI encodes UUID,
  date, Decimal). Never touch lazy attributes (async SQLAlchemy raises MissingGreenlet).
- After `db.flush()`, server defaults/updated_at are already loaded (`eager_defaults`), so returning a
  dumped row after a flush is fine.

## Patterns to reuse (look at `app/modules/administration/setup.py` and `people.py` as the reference style)
- DB session: `db: AsyncSession = Depends(get_db)`. It commits when the handler returns, rolls back on error.
  Do not call `commit()` yourself (only exception: persisting a counter before raising an error).
- Auth/permissions: `cu: CurrentUser = Depends(require_permission("students:read"))` or `get_current_user`.
  `CurrentUser` has `.id .roles .teacher_id .guardian_id .coordinator_section_ids .has_admin_scope .can(code)`.
- Data scoping (REQUIRED wherever a teacher or parent can reach student data):
  `visible_student_ids(db, cu)` (None = all), `assert_student_visible(db, cu, student_id)`,
  `assert_section_access(db, cu, section_id, coordinator_only=False)`, `teacher_section_ids(db, cu)`
  from `app/core/permissions.py`. Parents may only see their own children; teachers only their own
  sections (assigned subject or coordinator).
- Errors: `NotFound`, `Forbidden`, `Conflict`, `ValidationFailed` from `app/core/exceptions.py`
  (response body `{"error": {"code", "message", "details"}}`).
- Pagination: `params: PageParams = Depends()` + `paginate(db, stmt, params, mapper)` returns
  `{items,total,page,page_size}`. Non-paginated small lists return `{"items": [...]}`.
- Current academic year: `from app.core.year import current_year_id`.
- Audit sensitive writes: `await audit(db, cu.id, "update", "entity", id, before, after)` and
  `row_to_dict(obj)` from `app/core/audit.py`.
- Notifications: `from app.modules.communication.notifications import notify` (in-app always, email queued;
  SMS ONLY for pending fee reminders via `sms_to=`). Never send SMS or WhatsApp for anything else.
- Files: store uploads through `app/core/storage.py` (local folder `STORAGE_DIR`; created by the
  platform lead). Interface: `await save_upload(file: UploadFile, folder: str) -> str (url)`,
  `save_bytes(data, folder, filename) -> url`. Served under `/files/...`.
- Money is `Decimal` (`Numeric(12,2)`); never float arithmetic for money.
- Grades are `LKG, UKG, Grade 1..Grade 5`; all use the same marks-based grading. Subjects are Urdu, Tamil,
  English, EVS, Maths, Science, Moral Instruction / Humanity (LKG/UKG have no Science).
- Roles: super_admin, principal, admin_staff, accountant, teacher (implicit for every teacher),
  class_coordinator (implicit for a section's coordinator), specialist, parent. Permission codes live in
  `app/core/permission_codes.py`. If you need a new code, ADD it to `PERMISSIONS` and to the right roles
  in `ROLE_PERMISSIONS` (additive edit only, do not reorder or delete).

## Shared files: edit only additively and tell the lead
`permission_codes.py`, `seed.py`, `models.py` files of other modules, `main.py`. Prefer not to edit them. If a model
change is needed in your own module, edit it (tables are recreated from models in tests).

## Tests (required, run them)
- Put tests in `tests/test_<module>*.py`. Fixtures in `tests/conftest.py`: `client`, `admin` (super admin headers).
  Data helpers that write straight to the DB are in `tests/factories.py` (year, section, teacher, student,
  guardian logins). Do not depend on other modules' routers for test data.
- Run with your own database to avoid clashing with other workers:
  `cd /home/claude/school-erp/backend && TEST_DB_NAME=school_erp_test_<letter> .venv/bin/python -m pytest tests/test_<yours>.py -q`
- Every module needs: happy paths, validation errors, and permission/scope tests (e.g. a parent cannot read
  another child, a teacher cannot touch another section, a user without the permission gets 403).
- PostgreSQL must be running (`service postgresql start` if connection refused).

## Quality bar
- Follow API.md paths/permissions. Business rules from Architecture.md section 8 and Database.md constraints.
- Return helpful 4xx errors, never 500s for bad input. Validate with Pydantic (Field constraints, patterns).
- Keep code readable: small functions, comments only for non-obvious rules.
- Finish with a short report: what you built, endpoints that deviate from API.md (and why), shared files you
  touched, test results (counts), anything you could not finish.
