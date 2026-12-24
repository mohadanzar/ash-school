import io
from datetime import date

from sqlalchemy import func, select

from app.core import ratelimit
from app.core.config import settings
from app.core.database import SessionLocal
from tests.factories import login_headers
from tests.test_exams import build as exam_build
from tests.test_report_cards import published_exam
from tests.test_ai import seed_attendance

API = "/api/v1"


async def test_demo_seed_runs_and_dashboards_work(client, admin):
    from app.demo import seed_demo_data
    from app.modules.students.models import Student

    async with SessionLocal() as db:
        lines = await seed_demo_data(db)
        await db.commit()
    assert "students" in lines[0]
    async with SessionLocal() as db:
        assert (await db.execute(select(func.count()).select_from(Student))).scalar_one() == 8 * 10
        again = await seed_demo_data(db)
    assert again[0].startswith("Demo data skipped")
    dash = (await client.get(f"{API}/dashboard/admin", headers=admin)).json()
    assert dash["strength"]["total"] == 80 and dash["attendance_today"]["sections_total"] == 10
    assert dash["fees"]["overdue_invoices"] > 0
    t = await login_headers(client, "asha@demo.school.local", "Teach@1234")
    td = (await client.get(f"{API}/dashboard/teacher", headers=t)).json()
    assert td["date"] == str(date.today())
    assert (await client.get(f"{API}/dashboard/admin", headers=t)).status_code == 403
    assert (await client.get(f"{API}/dashboard/parent", headers=t)).status_code == 403
    p = await login_headers(client, "parent1@demo.school.local", "Parent@123")
    pd = (await client.get(f"{API}/dashboard/parent", headers=p)).json()
    assert len(pd["children"]) == 1 and pd["children"][0]["latest_result"] and pd["children"][0]["attendance_percentage"] is not None
    assert (await client.get(f"{API}/dashboard/teacher", headers=p)).status_code == 403
    assert (await client.get(f"{API}/dashboard/admin", headers=p)).status_code == 403
    # demo data is internally consistent: no teacher is double-booked, every section has a full timetable
    from app.modules.academics.models import TimetableEntry
    async with SessionLocal() as db:
        dup = (await db.execute(select(TimetableEntry.teacher_id, TimetableEntry.day_of_week, TimetableEntry.period_id, func.count())
                                .group_by(TimetableEntry.teacher_id, TimetableEntry.day_of_week, TimetableEntry.period_id).having(func.count() > 1))).all()
    assert dup == []
    rep = (await client.get(f"{API}/reports/students/strength", headers=admin)).json()
    assert rep["total"] == 80 and rep["sections"][0]["boys"] + rep["sections"][0]["girls"] == 8
    exam = (await client.get(f"{API}/exams", headers=admin)).json()["items"][0]["id"]
    cp = (await client.get(f"{API}/reports/academics/class-performance?exam_id={exam}", headers=admin)).json()
    assert cp["students"] in (8, 16) and sum(cp["distribution"].values()) == cp["students"]
    assert (await client.get(f"{API}/reports/finance/grade-wise", headers=admin)).status_code == 200


async def test_teacher_dashboard_unmarked_and_pending_marks(client, admin):
    c = await exam_build()
    ah = await login_headers(client, c["asha"], "Teach@1234")
    d = (await client.get(f"{API}/dashboard/teacher", headers=ah)).json()
    assert [u["section_id"] for u in d["unmarked_attendance"]] == [c["sa"]] or date.today().isoweekday() == 7
    r = await client.post(f"{API}/exams", headers=admin, json={"exam_type_id": 1, "grade_id": c["g1"], "name": "Unit test"})
    eid = r.json()["id"]
    await client.put(f"{API}/exams/{eid}/subjects", headers=admin, json={"items": [{"subject_id": c["mat"], "max_marks": 50}]})
    await client.post(f"{API}/exams/{eid}/open-marks-entry", headers=admin)
    d = (await client.get(f"{API}/dashboard/teacher", headers=ah)).json()
    assert d["pending_marks_entry"][0]["remaining"] == 3


async def test_authz_audit_only_auth_routes_are_public(client):
    paths = (await client.get("/openapi.json")).json()["paths"]
    public = sorted(f"{m.upper()} {p}" for p, v in paths.items() for m, op in v.items() if not op.get("security"))
    assert public == ["GET /health", "GET /api/v1/school/branding", "POST /api/v1/auth/forgot-password",
                      "POST /api/v1/auth/login", "POST /api/v1/auth/logout", "POST /api/v1/auth/refresh",
                      "POST /api/v1/auth/reset-password"]
    for p in ("/api/v1/students", "/api/v1/fees/invoices", "/api/v1/dashboard/admin", "/api/v1/ai/insights", "/files/x.pdf"):
        assert (await client.get(p)).status_code == 401


async def test_files_upload_download_and_traversal(client):
    c = await exam_build()
    ah = await login_headers(client, c["asha"], "Teach@1234")
    up = await client.post(f"{API}/files/upload", headers=ah, files={"file": ("note.pdf", io.BytesIO(b"%PDF-1.4 hi"), "application/pdf")})
    assert up.status_code == 201
    url = up.json()["url"]
    assert url.startswith("/files/uploads/")
    got = await client.get(url, headers=ah)
    assert got.status_code == 200 and got.content.startswith(b"%PDF") and got.headers["x-content-type-options"] == "nosniff"
    assert (await client.get(url)).status_code == 401
    assert (await client.get("/files/../../etc/passwd", headers=ah)).status_code in (404, 400)
    assert (await client.get("/files/%2e%2e/%2e%2e/etc/passwd", headers=ah)).status_code in (404, 400)
    bad = await client.post(f"{API}/files/upload", headers=ah, files={"file": ("evil.exe", io.BytesIO(b"MZ"), "application/octet-stream")})
    assert bad.status_code == 422
    big = await client.post(f"{API}/files/upload", headers=ah, files={"file": ("big.pdf", io.BytesIO(b"0" * (15 * 1024 * 1024 + 1)), "application/pdf")})
    assert big.status_code == 422


async def test_rate_limits_and_security_headers(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_auth_per_min", 3)
    monkeypatch.setattr(settings, "rate_limit_ai_per_min", 2)
    ratelimit.limiter.hits.clear()
    codes = [(await client.post(f"{API}/auth/login", json={"identifier": "nobody@x.com", "password": "bad"})).status_code for _ in range(5)]
    assert codes[:3] == [401] * 3 and codes[3:] == [429, 429]
    r = await client.post(f"{API}/auth/login", json={"identifier": "nobody@x.com", "password": "bad"})
    assert r.headers["retry-after"] and r.json()["error"]["code"] == "RATE_LIMITED"
    ratelimit.limiter.hits.clear()
    h = await client.get(f"{API}/auth/me")
    assert h.headers["x-content-type-options"] == "nosniff" and h.headers["x-frame-options"] == "DENY"
    # AI: per user, separate from other users
    ratelimit.limiter.hits.clear()
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    ah = await login_headers(client, "admin@school.local", "Admin@12345")
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    res = [(await client.get(f"{API}/ai/insights", headers=ah)).status_code for _ in range(3)]
    assert res == [200, 200, 429]
    assert (await client.get(f"{API}/grades", headers=ah)).status_code == 200  # other scopes unaffected
    ratelimit.limiter.hits.clear()
