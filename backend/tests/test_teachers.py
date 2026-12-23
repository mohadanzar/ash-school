from datetime import date

from app.core.database import SessionLocal
from app.modules.academics.models import Period, TimetableEntry
from tests.factories import (
    assign_teacher,
    grade,
    login_headers,
    make_guardian,
    make_section,
    make_staff_user,
    make_student,
    make_teacher,
    make_year,
    subject,
)

API = "/api/v1"


def teacher_payload(**over):
    body = {
        "first_name": "Meena", "last_name": "Iyer", "phone": "9876500001", "email": "meena@school.local",
        "joining_date": "2025-06-01", "create_login": True,
        "teacher": {"grade_ids": [1, 2], "highest_qualification": "B.Ed", "experience_years": 4},
    }
    body.update(over)
    return body


async def setup_school():
    """Year, two Grade-1 sections and one UKG section."""
    async with SessionLocal() as db:
        year = await make_year(db)
        g1a = await make_section(db, year, "Grade 1", "A")
        g1b = await make_section(db, year, "Grade 1", "B")
        ukg = await make_section(db, year, "UKG", "A")
        await db.commit()
        return year.id, g1a.id, g1b.id, ukg.id


async def test_register_teacher_creates_login_and_eligibility(client, admin):
    r = await client.post(f"{API}/teachers", json=teacher_payload(), headers=admin)
    assert r.status_code == 201, r.text
    body = r.json()
    tid = body.get("teacher_id") or body["teacher"]["id"]
    d = (await client.get(f"{API}/teachers/{tid}", headers=admin)).json()
    assert d["highest_qualification"] == "B.Ed"
    assert d["grade_ids"] == [1, 2]
    th = await login_headers(client, "meena@school.local", body["login"]["temporary_password"])
    me = (await client.get(f"{API}/me", headers=th)).json()
    assert "teacher" in me["roles"] and me["must_change_password"] is True
    # duplicate email -> conflict
    r = await client.post(f"{API}/teachers", json=teacher_payload(phone="9876500002"), headers=admin)
    assert r.status_code == 409


async def test_teacher_list_filters_and_permissions(client, admin):
    await client.post(f"{API}/teachers", json=teacher_payload(), headers=admin)
    r = await client.post(
        f"{API}/teachers",
        json=teacher_payload(first_name="Zoya", email="zoya@school.local", phone="9876500009",
                             teacher={"grade_ids": [5], "teacher_category": "specialist"}),
        headers=admin,
    )
    assert r.status_code == 201, r.text
    all_ = (await client.get(f"{API}/teachers", headers=admin)).json()
    assert all_["total"] == 2
    only_g1 = (await client.get(f"{API}/teachers?grade_id=3", headers=admin)).json()
    assert only_g1["total"] == 0
    only_g5 = (await client.get(f"{API}/teachers?grade_id=5", headers=admin)).json()
    assert only_g5["total"] == 1
    spec = (await client.get(f"{API}/teachers?category=specialist", headers=admin)).json()
    assert spec["total"] == 1
    # a parent has no access to the teacher register
    async with SessionLocal() as db:
        year = await make_year(db)
        sec = await make_section(db, year)
        st, _ = await make_student(db, year, sec)
        await make_guardian(db, st, "p@school.local")
        await db.commit()
    ph = await login_headers(client, "p@school.local", "Parent@123")
    assert (await client.post(f"{API}/teachers", json=teacher_payload(email="x@school.local", phone="1"), headers=ph)).status_code == 403


async def test_grade_eligibility_and_assignment_rules(client, admin):
    year_id, g1a, g1b, ukg = await setup_school()
    async with SessionLocal() as db:
        t, _ = await make_teacher(db, "Kavya", grades=["Grade 1"])
        t2, _ = await make_teacher(db, "Lena", grades=["Grade 1"])
        eng = await subject(db, "ENG")
        sci = await subject(db, "SCI")
        await db.commit()
        tid, t2id, eng_id, sci_id = t.id, t2.id, eng.id, sci.id

    def payload(section, subj, teacher):
        return {"section_id": str(section), "subject_id": str(subj), "teacher_id": str(teacher)}

    r = await client.post(f"{API}/teaching-assignments", json=payload(g1a, eng_id, tid), headers=admin)
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    # one teacher per (section, subject)
    assert (await client.post(f"{API}/teaching-assignments", json=payload(g1a, eng_id, t2id), headers=admin)).status_code == 409
    # not eligible for UKG
    assert (await client.post(f"{API}/teaching-assignments", json=payload(ukg, eng_id, tid), headers=admin)).status_code == 422
    # Science is not taught in UKG even for an eligible teacher
    await client.put(f"{API}/teachers/{tid}/grades", json={"grade_ids": [1, 2]}, headers=admin)
    r = await client.post(f"{API}/teaching-assignments", json=payload(ukg, sci_id, tid), headers=admin)
    assert r.status_code == 422
    # filters
    items = (await client.get(f"{API}/teaching-assignments?teacher_id={tid}", headers=admin)).json()["items"]
    assert len(items) == 1
    # removing eligibility for a grade the teacher already teaches is refused
    r = await client.put(f"{API}/teachers/{tid}/grades", json={"grade_ids": [2]}, headers=admin)
    assert r.status_code in (409, 422)
    assert (await client.delete(f"{API}/teaching-assignments/{aid}", headers=admin)).status_code == 204
    assert (await client.delete(f"{API}/teaching-assignments/{aid}", headers=admin)).status_code == 404


async def test_coordinator_endpoint_rules(client, admin):
    year_id, g1a, g1b, ukg = await setup_school()
    async with SessionLocal() as db:
        t, _ = await make_teacher(db, "Nila", grades=["Grade 1"])
        t_other, _ = await make_teacher(db, "Omar", grades=["UKG"])
        await db.commit()
        tid, oid = t.id, t_other.id
    ok = await client.put(f"{API}/sections/{g1a}/coordinator", json={"teacher_id": str(tid)}, headers=admin)
    assert ok.status_code == 200 and ok.json()["coordinator_teacher_id"] == str(tid)
    # one coordinator role per teacher per year
    assert (await client.put(f"{API}/sections/{g1b}/coordinator", json={"teacher_id": str(tid)}, headers=admin)).status_code == 409
    # grade eligibility
    assert (await client.put(f"{API}/sections/{g1b}/coordinator", json={"teacher_id": str(oid)}, headers=admin)).status_code == 422
    # coordinator can be removed
    r = await client.put(f"{API}/sections/{g1a}/coordinator", json={"teacher_id": None}, headers=admin)
    assert r.json()["coordinator_teacher_id"] is None


async def test_teacher_home_classes_timetable_coordinator(client):
    year_id, g1a, g1b, ukg = await setup_school()
    async with SessionLocal() as db:
        from sqlalchemy import select

        from app.modules.administration.models import Section

        sec_a = await db.get(Section, g1a)
        t, user = await make_teacher(db, "Priya", grades=["Grade 1"], coordinator_of=sec_a)
        year = await db.get(__import__("app.modules.administration.models", fromlist=["AcademicYear"]).AcademicYear, year_id)
        await assign_teacher(db, year, sec_a, "ENG", t)
        await assign_teacher(db, year, await db.get(Section, g1b), "MAT", t)
        period = (await db.execute(select(Period).where(Period.period_type == "class").order_by(Period.sort_order))).scalars().first()
        eng = await subject(db, "ENG")
        db.add(TimetableEntry(academic_year_id=year_id, section_id=g1a, day_of_week=1, period_id=period.id,
                              subject_id=eng.id, teacher_id=t.id, room="R1"))
        st, _ = await make_student(db, year, sec_a, "Ravi")
        await db.commit()
        email = user.email
    th = await login_headers(client, email, "Teach@1234")

    classes = (await client.get(f"{API}/teachers/me/classes", headers=th)).json()["items"]
    assert len(classes) == 2
    by_subject = {c["subject"]: c for c in classes}
    assert by_subject["English"]["is_coordinator"] is True
    assert by_subject["Maths"]["is_coordinator"] is False

    tt = (await client.get(f"{API}/teachers/me/timetable?week=2026-12-09", headers=th)).json()
    flat = [e for day in tt["days"] for e in day["periods"]]
    assert len(flat) == 1 and flat[0]["subject"] == "English"

    cs = await client.get(f"{API}/teachers/me/coordinator-section", headers=th)
    assert cs.status_code == 200
    assert cs.json()["section"]["name"] in ("A", "Grade 1 A") or "A" in str(cs.json()["section"])
    assert len(cs.json()["students"]) == 1

    # a non-coordinator teacher gets 404 here
    async with SessionLocal() as db:
        _, other = await make_teacher(db, "Quin", grades=["Grade 1"])
        await db.commit()
        other_email = other.email
    oh = await login_headers(client, other_email, "Teach@1234")
    assert (await client.get(f"{API}/teachers/me/coordinator-section", headers=oh)).status_code == 404
    assert (await client.get(f"{API}/teachers/me/classes", headers=oh)).json()["items"] == []


async def test_workload_specializations_and_specialist_directory(client, admin):
    year_id, g1a, g1b, ukg = await setup_school()
    async with SessionLocal() as db:
        t, _ = await make_teacher(db, "Ravi", grades=["Grade 1"], category="specialist")
        year = await make_year(db, "2027-28", current=False)
        await db.commit()
        tid = t.id
    r = await client.put(
        f"{API}/teachers/{tid}/specializations",
        json={"items": [{"specialization": "Music", "is_consultant": True,
                         "consultant_fee_per_session": 500, "available_days": ["Mon", "Wed"]}]},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    got = (await client.get(f"{API}/teachers/{tid}/specializations", headers=admin)).json()["items"]
    assert got[0]["specialization"] == "Music" and float(got[0]["consultant_fee_per_session"]) == 500
    sp = (await client.get(f"{API}/specialists?specialization=Music", headers=admin)).json()["items"]
    assert len(sp) == 1
    w = await client.get(f"{API}/teachers/{tid}/workload", headers=admin)
    assert w.status_code == 200
    # consultant sessions
    r = await client.post(
        f"{API}/consultant-sessions",
        json={"teacher_id": str(tid), "section_id": str(g1a), "session_date": "2026-12-15",
              "topic": "Rhythm", "fee": 500},
        headers=admin,
    )
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = await client.patch(f"{API}/consultant-sessions/{sid}", json={"status": "completed"}, headers=admin)
    assert r.json()["status"] == "completed"
    q = await client.post(f"{API}/teachers/{tid}/qualifications", json={"degree": "M.Mus", "year": 2018}, headers=admin)
    assert q.status_code == 201
    assert len((await client.get(f"{API}/teachers/{tid}/qualifications", headers=admin)).json()["items"]) == 1


async def test_teacher_cannot_manage_other_teachers(client):
    async with SessionLocal() as db:
        _, user = await make_teacher(db, "Sana", grades=["Grade 1"])
        await make_staff_user(db, "accountant", "acc@school.local")
        await db.commit()
        email = user.email
    th = await login_headers(client, email, "Teach@1234")
    assert (await client.post(f"{API}/teachers", json=teacher_payload(email="n@school.local", phone="3"), headers=th)).status_code == 403
    assert (await client.post(f"{API}/teaching-assignments", json={}, headers=th)).status_code in (403, 422)
    ah = await login_headers(client, "acc@school.local", "Staff@1234")
    assert (await client.get(f"{API}/teachers/me/classes", headers=ah)).status_code in (403, 200)
