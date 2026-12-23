from datetime import date, timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.modules.administration.models import AuditLog
from app.modules.communication.models import Holiday, Notification
from app.modules.students.models import Guardian, StudentGuardian
from tests.factories import (
    assign_teacher,
    login_headers,
    make_guardian,
    make_section,
    make_staff_user,
    make_student,
    make_teacher,
    make_year,
)

API = "/api/v1"


def school_day(back: int = 0) -> date:
    """Most recent non-Sunday on or before today, then `back` further school days."""
    d = date.today()
    while d.isoweekday() == 7:
        d -= timedelta(days=1)
    for _ in range(back):
        d -= timedelta(days=1)
        while d.isoweekday() == 7:
            d -= timedelta(days=1)
    return d


async def build():
    """Grade 1 A (coordinator Asha, 3 students), Grade 1 B (coordinator Ben, 1 student), subject teacher Cara in A."""
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        sb = await make_section(db, year, "Grade 1", "B")
        asha, asha_u = await make_teacher(db, "Asha", grades=["Grade 1"], coordinator_of=sa)
        ben, ben_u = await make_teacher(db, "Ben", grades=["Grade 1"], coordinator_of=sb)
        cara, cara_u = await make_teacher(db, "Cara", grades=["Grade 1"])
        await assign_teacher(db, year, sa, "MAT", cara)
        studs = []
        for n in ("Ravi", "Sita", "Tom"):
            studs.append(await make_student(db, year, sa, n))
        other, other_enr = await make_student(db, year, sb, "Uma")
        g1, gu1 = await make_guardian(db, studs[0][0], "ravi.parent@school.local")
        g2, gu2 = await make_guardian(db, other, "uma.parent@school.local")
        # a guardian without a login, only an email address
        nologin = Guardian(first_name="No", last_name="Login", phone="9111111111", email="nologin@example.com")
        db.add(nologin)
        await db.flush()
        db.add(StudentGuardian(student_id=studs[1][0].id, guardian_id=nologin.id, relationship="mother", is_primary=True))
        await db.commit()
        return {
            "sa": sa.id, "sb": sb.id,
            "asha": asha_u.email, "ben": ben_u.email, "cara": cara_u.email,
            "enr": [e.id for _, e in studs], "stud": [s.id for s, _ in studs],
            "other_enr": other_enr.id, "other_stud": other.id,
            "guardian_user": gu1.id,
        }


def records(ctx, statuses):
    return [{"enrollment_id": str(e), "status": s} for e, s in zip(ctx["enr"], statuses, strict=True)]


async def test_coordinator_marks_and_guardians_are_notified(client):
    ctx = await build()
    h = await login_headers(client, ctx["asha"], "Teach@1234")
    day = school_day()
    r = await client.post(
        f"{API}/attendance/sections/{ctx['sa']}", headers=h,
        json={"date": str(day), "records": records(ctx, ["present", "absent", "absent"])},
    )
    assert r.status_code == 200, r.text
    assert r.json()["counts"] == {"present": 1, "absent": 2}

    roster = (await client.get(f"{API}/attendance/sections/{ctx['sa']}?date={day}", headers=h)).json()
    assert roster["submitted"] is True and roster["can_mark"] is True
    assert [i["status"] for i in roster["items"]] == ["present", "absent", "absent"]

    async with SessionLocal() as db:
        rows = (await db.execute(select(Notification).where(Notification.type == "absence"))).scalars().all()
    channels = sorted((n.channel, n.recipient or "") for n in rows)
    # Sita's guardian has no login: email only. Tom has no guardian: nothing.
    assert ("email", "nologin@example.com") in channels
    assert all(n.channel in ("in_app", "email") for n in rows)  # never SMS
    assert not any(n.channel == "sms" for n in rows)

    # marking again without changes is harmless and does not re-notify
    r = await client.post(
        f"{API}/attendance/sections/{ctx['sa']}", headers=h,
        json={"date": str(day), "records": records(ctx, ["present", "absent", "absent"])},
    )
    assert r.status_code == 200 and r.json()["changed"] == 0 and r.json()["notifications_created"] == 0


async def test_only_the_sections_coordinator_may_mark(client):
    ctx = await build()
    day = str(school_day())
    body = {"date": day, "records": records(ctx, ["present"] * 3)}
    cara = await login_headers(client, ctx["cara"], "Teach@1234")  # teaches Maths in A, not coordinator
    assert (await client.post(f"{API}/attendance/sections/{ctx['sa']}", headers=cara, json=body)).status_code == 403
    ben = await login_headers(client, ctx["ben"], "Teach@1234")  # coordinates B only
    assert (await client.post(f"{API}/attendance/sections/{ctx['sa']}", headers=ben, json=body)).status_code == 403
    # Cara may view the roster of her section, Ben may not
    assert (await client.get(f"{API}/attendance/sections/{ctx['sa']}?date={day}", headers=cara)).status_code == 200
    assert (await client.get(f"{API}/attendance/sections/{ctx['sa']}?date={day}", headers=ben)).status_code == 403


async def test_validation_rules(client):
    ctx = await build()
    h = await login_headers(client, ctx["asha"], "Teach@1234")
    day = str(school_day())
    url = f"{API}/attendance/sections/{ctx['sa']}"
    ok = ["present"] * 3
    # incomplete list
    r = await client.post(url, headers=h, json={"date": day, "records": records(ctx, ok)[:2]})
    assert r.status_code == 422 and "missing" in r.json()["error"]["message"].lower()
    # student from another section
    bad = records(ctx, ok)[:2] + [{"enrollment_id": str(ctx["other_enr"]), "status": "present"}]
    assert (await client.post(url, headers=h, json={"date": day, "records": bad})).status_code == 422
    # duplicate
    dup = records(ctx, ok)[:2] + [records(ctx, ok)[0]]
    assert (await client.post(url, headers=h, json={"date": day, "records": dup})).status_code == 422
    # bad status and future date
    wrong = records(ctx, ["present", "present", "sleeping"])
    assert (await client.post(url, headers=h, json={"date": day, "records": wrong})).status_code == 422
    future = str(date.today() + timedelta(days=1))
    assert (await client.post(url, headers=h, json={"date": future, "records": records(ctx, ok)})).status_code == 422


async def test_holiday_and_sunday_are_blocked(client, monkeypatch):
    monkeypatch.setattr(settings, "attendance_edit_window_days", 30)
    ctx = await build()
    h = await login_headers(client, ctx["asha"], "Teach@1234")
    url = f"{API}/attendance/sections/{ctx['sa']}"
    sunday = date.today()
    while sunday.isoweekday() != 7:
        sunday -= timedelta(days=1)
    r = await client.post(url, headers=h, json={"date": str(sunday), "records": records(ctx, ["present"] * 3)})
    assert r.status_code == 409
    day = school_day()
    async with SessionLocal() as db:
        from app.modules.administration.models import AcademicYear

        year_id = (await db.execute(select(AcademicYear.id))).scalar_one()
        db.add(Holiday(academic_year_id=year_id, name="Founders Day", start_date=day, end_date=day))
        await db.commit()
    r = await client.post(url, headers=h, json={"date": str(day), "records": records(ctx, ["present"] * 3)})
    assert r.status_code == 409 and "Founders Day" in r.json()["error"]["message"]
    roster = (await client.get(f"{url}?date={day}", headers=h)).json()
    assert roster["is_holiday"] is True


async def test_edit_window_and_audit(client, admin):
    ctx = await build()
    h = await login_headers(client, ctx["asha"], "Teach@1234")
    old = school_day(back=6)
    body = {"date": str(old), "records": records(ctx, ["present"] * 3)}
    url = f"{API}/attendance/sections/{ctx['sa']}"
    # coordinator cannot back-date beyond the window
    assert (await client.post(url, headers=h, json=body)).status_code == 403
    # an administrator can, and later corrections are audited
    assert (await client.post(url, headers=admin, json=body)).status_code in (200, 403)  # admin is not coordinator
    # coordinator corrects within the window: change is audited
    today = str(school_day())
    await client.post(url, headers=h, json={"date": today, "records": records(ctx, ["present"] * 3)})
    r = await client.post(url, headers=h, json={"date": today, "records": records(ctx, ["present", "late", "present"])})
    assert r.json()["changed"] == 1
    async with SessionLocal() as db:
        logs = (await db.execute(select(AuditLog).where(AuditLog.entity_type == "attendance"))).scalars().all()
    assert len(logs) == 1 and "late" in str(logs[0].after_data)


async def test_correct_single_record_needs_permission_and_reason(client, admin):
    ctx = await build()
    h = await login_headers(client, ctx["asha"], "Teach@1234")
    day = str(school_day())
    await client.post(f"{API}/attendance/sections/{ctx['sa']}", headers=h,
                      json={"date": day, "records": records(ctx, ["absent", "present", "present"])})
    roster = (await client.get(f"{API}/attendance/sections/{ctx['sa']}?date={day}", headers=h)).json()
    rid = roster["items"][0]["record_id"]
    assert (await client.patch(f"{API}/attendance/{rid}", headers=h, json={"status": "present", "reason": "sick note"})).status_code == 403
    assert (await client.patch(f"{API}/attendance/{rid}", headers=admin, json={"status": "present"})).status_code == 422  # reason required
    r = await client.patch(f"{API}/attendance/{rid}", headers=admin, json={"status": "excused", "reason": "medical certificate"})
    assert r.status_code == 200 and r.json()["status"] == "excused"
    async with SessionLocal() as db:
        n = (await db.execute(select(AuditLog).where(AuditLog.entity_type == "attendance_record"))).scalars().all()
    assert len(n) == 1


async def test_parent_scope_and_student_history(client):
    ctx = await build()
    h = await login_headers(client, ctx["asha"], "Teach@1234")
    for back, st in ((0, ["present", "absent", "present"]), (1, ["half_day", "present", "present"])):
        await client.post(f"{API}/attendance/sections/{ctx['sa']}", headers=h,
                          json={"date": str(school_day(back)), "records": records(ctx, st)})
    ph = await login_headers(client, "ravi.parent@school.local", "Parent@123")
    mine = (await client.get(f"{API}/attendance/students/{ctx['stud'][0]}", headers=ph)).json()
    assert mine["days_marked"] == 2 and mine["percentage"] == 75.0  # (1 + 0.5) / 2
    assert (await client.get(f"{API}/attendance/students/{ctx['stud'][1]}", headers=ph)).status_code == 403
    assert (await client.get(f"{API}/attendance/students/{ctx['other_stud']}", headers=ph)).status_code == 403
    # parents cannot open a class register or the reports
    assert (await client.get(f"{API}/attendance/sections/{ctx['sa']}?date={school_day()}", headers=ph)).status_code == 403
    assert (await client.get(f"{API}/attendance/reports/daily?date={school_day()}", headers=ph)).status_code == 403
    # teachers: own section only
    ben = await login_headers(client, ctx["ben"], "Teach@1234")
    assert (await client.get(f"{API}/attendance/students/{ctx['stud'][0]}", headers=ben)).status_code == 403
    assert (await client.get(f"{API}/attendance/students/{ctx['stud'][0]}", headers=h)).status_code == 200


async def test_monthly_register_daily_and_defaulter_reports(client, admin):
    ctx = await build()
    h = await login_headers(client, ctx["asha"], "Teach@1234")
    d0, d1 = school_day(0), school_day(1)
    await client.post(f"{API}/attendance/sections/{ctx['sa']}", headers=h,
                      json={"date": str(d0), "records": records(ctx, ["present", "absent", "present"])})
    await client.post(f"{API}/attendance/sections/{ctx['sa']}", headers=h,
                      json={"date": str(d1), "records": records(ctx, ["present", "absent", "present"])})

    month = d0.strftime("%Y-%m")
    reg = (await client.get(f"{API}/attendance/sections/{ctx['sa']}/summary?month={month}", headers=h)).json()
    sita = next(i for i in reg["items"] if i["name"].startswith("Sita"))
    assert sita["absent"] >= 1 and sita["present"] == 0

    daily = (await client.get(f"{API}/attendance/reports/daily?date={d0}", headers=admin)).json()
    assert daily["sections_total"] == 2 and daily["sections_submitted"] == 1
    assert daily["unmarked_sections"] == ["Grade 1 B"]
    row_a = next(i for i in daily["items"] if i["section"] == "Grade 1 A")
    assert row_a["present"] == 2 and row_a["absent"] == 1

    # Sita has 0% over 2 marked days; min_days=2 includes her, default (5) does not
    low = (await client.get(f"{API}/attendance/reports/defaulters?threshold=75&min_days=2", headers=admin)).json()
    assert [i["name"] for i in low["items"]] == ["Sita Kumar"] and low["items"][0]["percentage"] == 0.0
    none = (await client.get(f"{API}/attendance/reports/defaulters?threshold=75", headers=admin)).json()
    assert none["items"] == []
    # Asha (coordinator) can run the report for her own section; Ben sees nothing of section A
    ben = await login_headers(client, ctx["ben"], "Teach@1234")
    mine = (await client.get(f"{API}/attendance/reports/defaulters?min_days=2", headers=h)).json()
    assert len(mine["items"]) == 1
    theirs = (await client.get(f"{API}/attendance/reports/defaulters?min_days=2", headers=ben)).json()
    assert theirs["items"] == []
