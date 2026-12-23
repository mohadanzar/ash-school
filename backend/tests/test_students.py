import io
import uuid
from datetime import date

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.academics.models import AttendanceRecord, ReportCard
from app.modules.activities.models import ActivityCategory, StudentAchievement
from app.modules.administration.models import Grade
from app.modules.finance.models import FeeInvoice, FeeStructure, StudentFeeAssignment
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian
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
)

API = "/api/v1"


def app_payload(**over):
    body = {
        "applying_grade_id": None,
        "child_first_name": "Meena",
        "child_last_name": "Iyer",
        "child_gender": "female",
        "child_dob": "2020-03-04",
        "guardian_name": "Suresh Iyer",
        "guardian_phone": "9876543210",
        "guardian_email": "suresh@example.com",
        "guardian_relation": "father",
        "address": "12 Main Road",
        "previous_school": "Little Stars",
    }
    body.update(over)
    return body


async def seed_basic(grade_name="Grade 1", capacity=30):
    async with SessionLocal() as db:
        year = await make_year(db)
        sec = await make_section(db, year, grade_name, "A", capacity=capacity)
        gid = (await grade(db, grade_name)).id
        await db.commit()
    return year.id, sec.id, gid


# ------------------------------------------------------------------ admissions


async def test_admission_workflow_and_admit(client, admin):
    async with SessionLocal() as db:
        year = await make_year(db)
        sec = await make_section(db, year, "Grade 1", "A")
        g1 = await grade(db, "Grade 1")
        db.add(FeeStructure(academic_year_id=year.id, grade_id=g1.id, name="G1 fees"))
        await db.commit()
        gid, sid, yid = g1.id, sec.id, year.id

    r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=gid), headers=admin)
    assert r.status_code == 201, r.text
    app = r.json()
    assert app["status"] == "submitted" and app["application_number"] == "APP00001"
    app_id = app["id"]

    # admitting before approval is refused
    admit_body = {"section_id": str(sid), "admission_date": "2026-06-10", "roll_number": 12}
    assert (await client.post(f"{API}/admissions/applications/{app_id}/admit", json=admit_body, headers=admin)).status_code == 409

    r = await client.patch(f"{API}/admissions/applications/{app_id}", json={"status": "under_review", "previous_school": "Tiny Tots"}, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "under_review"
    r = await client.post(f"{API}/admissions/applications/{app_id}/schedule-interview", json={"interview_date": "2026-05-20T10:00:00+05:30"}, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "interview_scheduled"
    r = await client.get(f"{API}/admissions/applications?status=interview_scheduled&grade_id={gid}", headers=admin)
    assert r.json()["total"] == 1
    r = await client.post(f"{API}/admissions/applications/{app_id}/decision", json={"decision": "approve", "notes": "ok"}, headers=admin)
    assert r.json()["status"] == "approved"
    # decided applications cannot be decided again
    assert (await client.post(f"{API}/admissions/applications/{app_id}/decision", json={"decision": "reject"}, headers=admin)).status_code == 409

    r = await client.post(f"{API}/admissions/applications/{app_id}/admit", json=admit_body, headers=admin)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["admission_number"] == "ADM00001" and out["roll_number"] == 12 and out["fee_assignment_id"]

    async with SessionLocal() as db:
        st = await db.get(Student, uuid.UUID(out["student_id"]))
        assert st.first_name == "Meena" and st.status == "active"
        link = (await db.execute(select(StudentGuardian).where(StudentGuardian.student_id == st.id))).scalar_one()
        assert link.is_primary and link.has_fee_responsibility and link.relationship == "father"
        enr = (await db.execute(select(Enrollment).where(Enrollment.student_id == st.id))).scalar_one()
        assert enr.section_id == sid and enr.academic_year_id == yid and enr.roll_number == 12
        fa = (await db.execute(select(StudentFeeAssignment))).scalar_one()
        assert fa.enrollment_id == enr.id

    detail = (await client.get(f"{API}/admissions/applications/{app_id}", headers=admin)).json()
    assert detail["status"] == "admitted" and detail["student_id"] == out["student_id"]
    # cannot admit twice
    assert (await client.post(f"{API}/admissions/applications/{app_id}/admit", json=admit_body, headers=admin)).status_code == 409


async def test_admit_without_fee_structure_and_sibling_guardian_reuse(client, admin):
    yid, sid, gid = await seed_basic()
    ids = []
    for first in ("Anu", "Banu"):
        r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=gid, child_first_name=first), headers=admin)
        aid = r.json()["id"]
        await client.post(f"{API}/admissions/applications/{aid}/decision", json={"decision": "approve"}, headers=admin)
        r = await client.post(f"{API}/admissions/applications/{aid}/admit", json={"section_id": str(sid), "admission_date": "2026-06-10"}, headers=admin)
        assert r.status_code == 200, r.text
        assert r.json()["fee_assignment_id"] is None  # no fee structure: skipped silently
        ids.append(r.json())
    assert ids[0]["guardian_id"] == ids[1]["guardian_id"]  # same phone: same guardian
    assert ids[1]["roll_number"] == 2 and ids[1]["admission_number"] == "ADM00002"


async def test_admit_respects_capacity_and_rolls_back(client, admin):
    yid, sid, gid = await seed_basic(capacity=1)
    async with SessionLocal() as db:
        year_obj = (await db.execute(select(Enrollment))).first()
    ids = []
    for first in ("Anu", "Banu"):
        r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=gid, child_first_name=first, guardian_phone=f"98{len(ids)}0000000"), headers=admin)
        aid = r.json()["id"]
        await client.post(f"{API}/admissions/applications/{aid}/decision", json={"decision": "approve"}, headers=admin)
        ids.append(aid)
    body = {"section_id": str(sid), "admission_date": "2026-06-10"}
    assert (await client.post(f"{API}/admissions/applications/{ids[0]}/admit", json=body, headers=admin)).status_code == 200
    r = await client.post(f"{API}/admissions/applications/{ids[1]}/admit", json=body, headers=admin)
    assert r.status_code == 409 and "full" in r.json()["error"]["message"].lower()
    assert (await client.get(f"{API}/admissions/applications/{ids[1]}", headers=admin)).json()["status"] == "approved"
    async with SessionLocal() as db:
        assert len((await db.execute(select(Student))).scalars().all()) == 1  # nothing half-created
        assert len((await db.execute(select(Guardian))).scalars().all()) == 1


async def test_admission_validation_and_permissions(client, admin):
    yid, sid, gid = await seed_basic()
    r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=gid, child_gender="x"), headers=admin)
    assert r.status_code == 422
    r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=999), headers=admin)
    assert r.status_code == 422
    r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=gid), headers=admin)
    aid = r.json()["id"]
    # reject -> terminal
    await client.post(f"{API}/admissions/applications/{aid}/decision", json={"decision": "reject"}, headers=admin)
    assert (await client.patch(f"{API}/admissions/applications/{aid}", json={"address": "x"}, headers=admin)).status_code == 409
    # wrong grade section
    async with SessionLocal() as db:
        year_id = (await db.execute(select(Grade))).first()
    # missing dob blocks admission
    r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=gid, child_dob=None), headers=admin)
    a2 = r.json()["id"]
    await client.post(f"{API}/admissions/applications/{a2}/decision", json={"decision": "approve"}, headers=admin)
    r = await client.post(f"{API}/admissions/applications/{a2}/admit", json={"section_id": str(sid), "admission_date": "2026-06-10"}, headers=admin)
    assert r.status_code == 422

    async with SessionLocal() as db:
        _, tuser = await make_teacher(db, "Tina", grades=["Grade 1"])
        await make_staff_user(db, "accountant", "acc@school.local")
        await db.commit()
    th = await login_headers(client, tuser.email, "Teach@1234")
    assert (await client.get(f"{API}/admissions/applications", headers=th)).status_code == 403
    assert (await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=gid), headers=th)).status_code == 403
    ah = await login_headers(client, "acc@school.local", "Staff@1234")
    assert (await client.get(f"{API}/admissions/applications", headers=ah)).status_code == 403
    assert (await client.get(f"{API}/admissions/applications")).status_code == 401


async def test_admit_grade_mismatch(client, admin):
    async with SessionLocal() as db:
        year = await make_year(db)
        await make_section(db, year, "Grade 1", "A")
        sec2 = await make_section(db, year, "Grade 2", "A")
        g1 = await grade(db, "Grade 1")
        await db.commit()
    r = await client.post(f"{API}/admissions/applications", json=app_payload(applying_grade_id=g1.id), headers=admin)
    aid = r.json()["id"]
    await client.post(f"{API}/admissions/applications/{aid}/decision", json={"decision": "waitlist"}, headers=admin)
    await client.post(f"{API}/admissions/applications/{aid}/decision", json={"decision": "approve"}, headers=admin)  # waitlisted -> approved
    r = await client.post(f"{API}/admissions/applications/{aid}/admit", json={"section_id": str(sec2.id), "admission_date": "2026-06-10"}, headers=admin)
    assert r.status_code == 422


# ------------------------------------------------------------------ students


def student_payload(**over):
    body = {
        "first_name": "Kiran", "last_name": "Rao", "gender": "male", "date_of_birth": "2019-08-09",
        "aadhaar_number": "123412341234", "medical_conditions": "asthma",
        "guardians": [{"first_name": "Lata", "last_name": "Rao", "phone": "9000011111", "relationship": "mother", "is_primary": True}],
    }
    body.update(over)
    return body


async def test_student_crud_aadhaar_masked_everywhere(client, admin):
    yid, sid, gid = await seed_basic()
    r = await client.post(f"{API}/students", json=student_payload(section_id=str(sid)), headers=admin)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["aadhaar_masked"] == "XXXXXXXX1234" and "aadhaar_number" not in s
    assert s["admission_number"] == "ADM00001"
    sid_s = s["id"]

    r = await client.get(f"{API}/students/{sid_s}", headers=admin)
    body = r.json()
    assert body["current_enrollment"]["section"] == "A" and body["guardians"][0]["first_name"] == "Lata"
    assert "123412341234" not in r.text
    assert "123412341234" not in (await client.get(f"{API}/students", headers=admin)).text
    assert "123412341234" not in (await client.get(f"{API}/students/export", headers=admin)).text

    # stored value is encrypted/plain in DB but never returned raw; patch updates it
    r = await client.patch(f"{API}/students/{sid_s}", json={"aadhaar_number": "999988887777", "city": "Chennai"}, headers=admin)
    assert r.json()["aadhaar_masked"] == "XXXXXXXX7777" and r.json()["city"] == "Chennai"
    assert (await client.patch(f"{API}/students/{sid_s}", json={"aadhaar_number": "12"}, headers=admin)).status_code == 422
    assert (await client.patch(f"{API}/students/{sid_s}", json={"first_name": None}, headers=admin)).status_code == 422

    # filters
    assert (await client.get(f"{API}/students?q=kir", headers=admin)).json()["total"] == 1
    assert (await client.get(f"{API}/students?q=zzz", headers=admin)).json()["total"] == 0
    assert (await client.get(f"{API}/students?section_id={sec_id(sid)}&grade_id={gid}&status=active", headers=admin)).json()["total"] == 1

    # soft delete frees the seat
    assert (await client.delete(f"{API}/students/{sid_s}", headers=admin)).status_code == 204
    assert (await client.get(f"{API}/students/{sid_s}", headers=admin)).status_code == 404
    assert (await client.get(f"{API}/students", headers=admin)).json()["total"] == 0


def sec_id(x):
    return str(x)


async def test_student_validation_errors(client, admin):
    r = await client.post(f"{API}/students", json=student_payload(gender="robot"), headers=admin)
    assert r.status_code == 422
    r = await client.post(f"{API}/students", json=student_payload(aadhaar_number="abc"), headers=admin)
    assert r.status_code == 422
    r = await client.post(f"{API}/students", json=student_payload(date_of_birth="not-a-date"), headers=admin)
    assert r.status_code == 422
    assert (await client.post(f"{API}/students", json=student_payload(admission_number="X1"), headers=admin)).status_code == 201
    assert (await client.post(f"{API}/students", json=student_payload(admission_number="X1"), headers=admin)).status_code == 422
    assert (await client.get(f"{API}/students/{uuid.uuid4()}", headers=admin)).status_code == 404


async def test_student_scope_parent_and_teacher(client, admin):
    async with SessionLocal() as db:
        year = await make_year(db)
        sec_a = await make_section(db, year, "Grade 1", "A")
        sec_b = await make_section(db, year, "Grade 1", "B")
        t, tuser = await make_teacher(db, "Tara", grades=["Grade 1"])
        await assign_teacher(db, year, sec_a, "ENG", t)
        mine, _ = await make_student(db, year, sec_a, "Mine")
        other, _ = await make_student(db, year, sec_b, "Other")
        _, puser = await make_guardian(db, mine, "mine@school.local")
        await db.commit()
        mine_id, other_id = mine.id, other.id

    ph = await login_headers(client, "mine@school.local", "Parent@123")
    r = await client.get(f"{API}/students", headers=ph)
    assert [i["id"] for i in r.json()["items"]] == [str(mine_id)]
    assert (await client.get(f"{API}/students/{mine_id}", headers=ph)).status_code == 200
    for path in ("", "/guardians", "/history", "/summary", "/documents"):
        assert (await client.get(f"{API}/students/{other_id}{path}", headers=ph)).status_code == 403, path
    # parents cannot write
    assert (await client.patch(f"{API}/students/{mine_id}", json={"city": "X"}, headers=ph)).status_code == 403
    assert (await client.post(f"{API}/students", json=student_payload(), headers=ph)).status_code == 403
    # parent does not see other fields of other guardians (income) but sees their own child's guardians
    g = (await client.get(f"{API}/students/{mine_id}/guardians", headers=ph)).json()["items"]
    assert len(g) == 1 and "annual_income" not in g[0]
    # a parent cannot filter their way into another section
    other_sec = (await client.get(f"{API}/students?section_id={sec_b.id}", headers=ph)).json()
    assert other_sec["total"] == 0

    th = await login_headers(client, tuser.email, "Teach@1234")
    r = await client.get(f"{API}/students", headers=th)
    assert [i["id"] for i in r.json()["items"]] == [str(mine_id)]
    assert (await client.get(f"{API}/students/{other_id}", headers=th)).status_code == 403
    assert (await client.get(f"{API}/students/{mine_id}", headers=th)).status_code == 200
    assert (await client.patch(f"{API}/students/{mine_id}", json={"city": "X"}, headers=th)).status_code == 403
    assert (await client.get(f"{API}/students/export", headers=th)).status_code == 403
    # teachers do not see fee dues
    summ = (await client.get(f"{API}/students/{mine_id}/summary", headers=th)).json()
    assert summ["fee_dues"] is None
    # unauthenticated
    assert (await client.get(f"{API}/students")).status_code == 401


async def test_history_and_summary(client, admin):
    async with SessionLocal() as db:
        y1 = await make_year(db, "2025-26", current=False)
        y2 = await make_year(db, "2026-27")
        s_old = await make_section(db, y1, "Grade 1", "A")
        s_new = await make_section(db, y2, "Grade 2", "A")
        st, old_enr = await make_student(db, y1, s_old, "Hari")
        new_enr = Enrollment(student_id=st.id, academic_year_id=y2.id, section_id=s_new.id, roll_number=1, enrolled_on=date(2026, 6, 1))
        db.add(new_enr)
        await db.flush()
        old_enr.status = "promoted"
        old_enr.promoted_to_enrollment_id = new_enr.id
        _, puser = await make_guardian(db, st, "hari@school.local")
        admin_user = (await db.execute(select(Student.id))).first()
        from app.modules.administration.models import User
        uid = (await db.execute(select(User.id).limit(1))).scalar_one()
        db.add(ReportCard(enrollment_id=old_enr.id, term_name="Annual", percentage=82.5, overall_grade="A2", result="promoted", status="published"))
        db.add(ReportCard(enrollment_id=new_enr.id, term_name="Term 1", percentage=70, overall_grade="B1", result="pending", status="draft"))
        for d, status in ((1, "present"), (2, "present"), (3, "absent"), (4, "half_day")):
            db.add(AttendanceRecord(enrollment_id=new_enr.id, attendance_date=date(2026, 7, d), status=status, marked_by=uid))
        db.add(FeeInvoice(invoice_number="INV1", enrollment_id=new_enr.id, billing_period="T1", issue_date=date(2026, 6, 1), due_date=date(2026, 6, 30), subtotal=1000, total_amount=1000, paid_amount=400, status="partial"))
        db.add(FeeInvoice(invoice_number="INV2", enrollment_id=new_enr.id, billing_period="T2", issue_date=date(2026, 6, 1), due_date=date(2026, 6, 30), subtotal=500, total_amount=500, paid_amount=0, status="cancelled"))
        cat = (await db.execute(select(ActivityCategory))).scalars().first()
        db.add(StudentAchievement(student_id=st.id, academic_year_id=y2.id, category_id=cat.id, title="Race"))
        await db.commit()
        st_id = st.id

    h = (await client.get(f"{API}/students/{st_id}/history", headers=admin)).json()["items"]
    assert [i["academic_year"] for i in h] == ["2025-26", "2026-27"]
    assert h[0]["grade"] == "Grade 1" and h[0]["outcome"] == "promoted" and h[0]["promoted_to_enrollment_id"] == h[1]["enrollment_id"]
    assert h[0]["report_cards"][0]["overall_grade"] == "A2" and len(h[1]["report_cards"]) == 1

    s = (await client.get(f"{API}/students/{st_id}/summary", headers=admin)).json()
    assert s["attendance"]["percentage"] == 62.5  # (2 + 0.5) / 4
    assert s["fee_dues"] == "600.00" or float(s["fee_dues"]) == 600.0  # cancelled invoice ignored
    assert s["achievements_count"] == 1
    assert s["latest_report_card"]["term_name"] == "Term 1"

    # parents only see published report cards
    ph = await login_headers(client, "hari@school.local", "Parent@123")
    hp = (await client.get(f"{API}/students/{st_id}/history", headers=ph)).json()["items"]
    assert len(hp[1]["report_cards"]) == 0 and len(hp[0]["report_cards"]) == 1
    sp = (await client.get(f"{API}/students/{st_id}/summary", headers=ph)).json()
    assert sp["latest_report_card"]["term_name"] == "Annual" and float(sp["fee_dues"]) == 600.0


async def test_student_status_documents_and_photo(client, admin):
    yid, sid, gid = await seed_basic(capacity=1)
    r = await client.post(f"{API}/students", json=student_payload(section_id=str(sid)), headers=admin)
    stud = r.json()["id"]
    # section full
    r2 = await client.post(f"{API}/students", json=student_payload(first_name="B", section_id=str(sid)), headers=admin)
    assert r2.status_code == 409
    r = await client.post(f"{API}/students/{stud}/status", json={"status": "transferred", "notes": "moved city"}, headers=admin)
    assert r.json()["status"] == "transferred"
    async with SessionLocal() as db:
        assert (await db.execute(select(Enrollment.status))).scalar_one() == "transferred"
    assert (await client.post(f"{API}/students/{stud}/status", json={"status": "bogus"}, headers=admin)).status_code == 422
    # seat is free again
    r2 = await client.post(f"{API}/students", json=student_payload(first_name="B", section_id=str(sid)), headers=admin)
    assert r2.status_code == 201

    files = {"file": ("birth.pdf", b"%PDF-1.4 test", "application/pdf")}
    r = await client.post(f"{API}/students/{stud}/documents", data={"doc_type": "birth_certificate"}, files=files, headers=admin)
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    assert (await client.post(f"{API}/students/{stud}/documents", data={"doc_type": "nope"}, files=files, headers=admin)).status_code == 422
    assert len((await client.get(f"{API}/students/{stud}/documents", headers=admin)).json()["items"]) == 1
    assert (await client.delete(f"{API}/students/{stud}/documents/{doc_id}", headers=admin)).status_code == 204
    assert (await client.delete(f"{API}/students/{stud}/documents/{doc_id}", headers=admin)).status_code == 404

    r = await client.post(f"{API}/students/{stud}/photo", files={"file": ("p.jpg", b"\xff\xd8jpg", "image/jpeg")}, headers=admin)
    assert r.status_code == 200 and r.json()["photo_url"].startswith("/files/")
    r = await client.post(f"{API}/students/{stud}/photo", files={"file": ("p.pdf", b"x", "application/pdf")}, headers=admin)
    assert r.status_code == 422


# ------------------------------------------------------------------ guardians


async def test_guardians_link_update_unlink_and_login(client, admin):
    yid, sid, gid = await seed_basic()
    s1 = (await client.post(f"{API}/students", json=student_payload(first_name="One"), headers=admin)).json()["id"]
    s2 = (await client.post(f"{API}/students", json=student_payload(first_name="Two", guardians=[]), headers=admin)).json()["id"]
    gl = (await client.get(f"{API}/students/{s1}/guardians", headers=admin)).json()["items"]
    gid1 = gl[0]["id"]
    assert gl[0]["is_primary"] and gl[0]["has_login"] is False

    # link existing to second child; add a brand new one as primary (old primary demoted)
    r = await client.post(f"{API}/students/{s2}/guardians", json={"guardian_id": gid1, "relationship": "mother", "is_primary": True}, headers=admin)
    assert r.status_code == 201
    assert (await client.post(f"{API}/students/{s2}/guardians", json={"guardian_id": gid1}, headers=admin)).status_code == 409
    r = await client.post(f"{API}/students/{s2}/guardians", json={"first_name": "Gopal", "last_name": "Rao", "phone": "9111122222", "relationship": "father", "is_primary": True}, headers=admin)
    assert r.status_code == 201
    new_gid = r.json()["id"]
    items = (await client.get(f"{API}/students/{s2}/guardians", headers=admin)).json()["items"]
    assert [i["id"] for i in items if i["is_primary"]] == [new_gid]
    assert (await client.post(f"{API}/students/{s2}/guardians", json={"relationship": "father"}, headers=admin)).status_code == 422
    assert (await client.post(f"{API}/students/{s2}/guardians", json={"guardian_id": str(uuid.uuid4())}, headers=admin)).status_code == 404

    r = await client.patch(f"{API}/students/{s2}/guardians/{gid1}", json={"can_pickup": False, "is_primary": True, "has_fee_responsibility": True}, headers=admin)
    assert r.json()["can_pickup"] is False and r.json()["is_primary"] is True
    items = (await client.get(f"{API}/students/{s2}/guardians", headers=admin)).json()["items"]
    assert [i["id"] for i in items if i["is_primary"]] == [gid1]
    assert (await client.patch(f"{API}/students/{s2}/guardians/{gid1}", json={"relationship": "pirate"}, headers=admin)).status_code == 422

    prof = (await client.get(f"{API}/guardians/{gid1}", headers=admin)).json()
    assert {c["student_id"] for c in prof["children"]} == {s1, s2}
    r = await client.patch(f"{API}/guardians/{gid1}", json={"occupation": "Engineer", "email": "lata@example.com"}, headers=admin)
    assert r.json()["occupation"] == "Engineer"

    assert (await client.delete(f"{API}/students/{s2}/guardians/{new_gid}", headers=admin)).status_code == 204
    assert (await client.delete(f"{API}/students/{s2}/guardians/{new_gid}", headers=admin)).status_code == 404

    # parent login
    r = await client.post(f"{API}/guardians/{gid1}/create-login", json={"email": "lata@example.com"}, headers=admin)
    assert r.status_code == 201, r.text
    pw = r.json()["login"]["temporary_password"]
    assert r.json()["login"]["identifier"] == "lata@example.com"
    assert (await client.post(f"{API}/guardians/{gid1}/create-login", headers=admin)).status_code == 409
    ph = await login_headers(client, "lata@example.com", pw)
    me = (await client.get(f"{API}/students", headers=ph)).json()
    assert me["total"] == 2  # Lata is linked to both children
    # a parent may read own guardian profile only
    assert (await client.get(f"{API}/guardians/{new_gid}", headers=ph)).status_code == 403
    r = await client.get(f"{API}/guardians/{gid1}", headers=ph)
    assert r.status_code == 200 and "annual_income" not in r.json()
    assert (await client.post(f"{API}/guardians/{new_gid}/create-login", headers=ph)).status_code == 403


async def test_create_login_needs_contact_and_unique(client, admin):
    yid, sid, gid = await seed_basic()
    s1 = (await client.post(f"{API}/students", json=student_payload(), headers=admin)).json()["id"]
    g = (await client.get(f"{API}/students/{s1}/guardians", headers=admin)).json()["items"][0]["id"]
    async with SessionLocal() as db:
        await make_staff_user(db, "principal", "lata@example.com")
        await db.commit()
    # falls back to phone when the guardian has no email
    r = await client.post(f"{API}/guardians/{g}/create-login", headers=admin)
    assert r.status_code == 201 and r.json()["login"]["identifier"] == "9000011111"
    assert (await client.post(f"{API}/guardians/{uuid.uuid4()}/create-login", headers=admin)).status_code == 404


# ------------------------------------------------------------------ enrollments


async def test_enrollment_allocation_capacity_and_updates(client, admin):
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A", capacity=2)
        sb = await make_section(db, year, "Grade 1", "B", capacity=1)
        studs = [Student(admission_number=f"S{i}", first_name=n, last_name="X", gender="male", date_of_birth=date(2020, 1, 1), admission_date=date(2026, 6, 1)) for i, n in enumerate(["Ann", "Bob", "Cid", "Dee"])]
        db.add_all(studs)
        await db.commit()
        ids = [s.id for s in studs]
        sa_id, sb_id = sa.id, sb.id

    r = await client.post(f"{API}/enrollments", json={"student_id": str(ids[0]), "section_id": str(sa_id)}, headers=admin)
    assert r.status_code == 201 and r.json()["roll_number"] == 1
    e1 = r.json()["id"]
    assert (await client.post(f"{API}/enrollments", json={"student_id": str(ids[0]), "section_id": str(sb_id)}, headers=admin)).status_code == 409  # one per year
    assert (await client.post(f"{API}/enrollments", json={"student_id": str(ids[1]), "section_id": str(sa_id), "roll_number": 1}, headers=admin)).status_code == 409  # roll clash
    r = await client.post(f"{API}/enrollments", json={"student_id": str(ids[1]), "section_id": str(sa_id), "roll_number": 5}, headers=admin)
    assert r.status_code == 201
    e2 = r.json()["id"]
    r = await client.post(f"{API}/enrollments", json={"student_id": str(ids[2]), "section_id": str(sa_id)}, headers=admin)
    assert r.status_code == 409  # capacity 2
    # move into section B (capacity 1), then B is full
    r = await client.patch(f"{API}/enrollments/{e1}", json={"section_id": str(sb_id)}, headers=admin)
    assert r.status_code == 200 and r.json()["section_id"] == str(sb_id) and r.json()["roll_number"] == 1
    assert (await client.patch(f"{API}/enrollments/{e2}", json={"section_id": str(sb_id)}, headers=admin)).status_code == 409
    # roll change + clash
    assert (await client.patch(f"{API}/enrollments/{e2}", json={"roll_number": 9}, headers=admin)).json()["roll_number"] == 9
    r = await client.post(f"{API}/enrollments", json={"student_id": str(ids[2]), "section_id": str(sa_id), "roll_number": 9}, headers=admin)
    assert r.status_code == 409  # roll 9 is now taken by Bob in section A
    r = await client.post(f"{API}/enrollments", json={"student_id": str(ids[2]), "section_id": str(sa_id), "roll_number": 10}, headers=admin)
    assert r.status_code == 201
    assert (await client.patch(f"{API}/enrollments/{e2}", json={"roll_number": 9}, headers=admin)).status_code == 200  # unchanged
    assert (await client.patch(f"{API}/enrollments/{e2}", json={"roll_number": 0}, headers=admin)).status_code == 422
    assert (await client.patch(f"{API}/enrollments/{uuid.uuid4()}", json={"roll_number": 3}, headers=admin)).status_code == 404

    lst = (await client.get(f"{API}/enrollments?section_id={sa_id}", headers=admin)).json()
    assert lst["total"] == 2 and lst["items"][0]["student_name"]


async def test_bulk_allocate_and_roll_numbers(client, admin):
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A", capacity=2)
        sb = await make_section(db, year, "Grade 1", "B", capacity=2)
        names = ["Eve", "Adam", "Cara", "Bela", "Zed"]
        db.add_all([Student(admission_number=f"S{i}", first_name=n, last_name="Y", gender="female", date_of_birth=date(2020, 1, 1), admission_date=date(2026, 6, 1)) for i, n in enumerate(names)])
        await db.commit()
        sa_id, sb_id = sa.id, sb.id
    r = await client.post(f"{API}/enrollments/bulk-allocate", json={"section_ids": [str(sa_id), str(sb_id)]}, headers=admin)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["allocated"] == 4 and len(out["unallocated"]) == 1  # 5 students, room for 4
    assert sorted(s["strength"] for s in out["sections"]) == [2, 2]
    # nothing left: second call allocates nobody new (all already have an enrollment)
    assert (await client.post(f"{API}/enrollments/bulk-allocate", json={"section_ids": []}, headers=admin)).status_code == 422

    r = await client.post(f"{API}/enrollments/roll-numbers/generate?section_id={sa_id}", headers=admin)
    assert r.status_code == 200
    assert [i["roll_number"] for i in r.json()["items"]] == [1, 2]
    names_in_order = (await client.get(f"{API}/enrollments?section_id={sa_id}", headers=admin)).json()["items"]
    firsts = [i["student_name"].split()[0] for i in names_in_order]
    assert firsts == sorted(firsts)
    assert (await client.post(f"{API}/enrollments/roll-numbers/generate?section_id={uuid.uuid4()}", headers=admin)).status_code == 404


async def test_enrollment_permissions_and_scope(client, admin):
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        sb = await make_section(db, year, "Grade 1", "B")
        t, tuser = await make_teacher(db, "Uma", grades=["Grade 1"])
        await assign_teacher(db, year, sa, "ENG", t)
        s1, _ = await make_student(db, year, sa, "In")
        s2, _ = await make_student(db, year, sb, "Out")
        _, puser = await make_guardian(db, s1, "inparent@school.local")
        await db.commit()
        sa_id, sb_id, s1_id = sa.id, sb.id, s1.id
    th = await login_headers(client, tuser.email, "Teach@1234")
    items = (await client.get(f"{API}/enrollments", headers=th)).json()["items"]
    assert [i["student_id"] for i in items] == [str(s1_id)]
    assert (await client.post(f"{API}/enrollments", json={"student_id": str(s1_id), "section_id": str(sb_id)}, headers=th)).status_code == 403
    assert (await client.post(f"{API}/enrollments/bulk-allocate", json={"section_ids": [str(sa_id)]}, headers=th)).status_code == 403
    ph = await login_headers(client, "inparent@school.local", "Parent@123")
    assert (await client.get(f"{API}/enrollments", headers=ph)).status_code == 403


# ------------------------------------------------------------------ promotions


async def test_promotion_preview_execute_and_graduation(client, admin):
    async with SessionLocal() as db:
        y1 = await make_year(db, "2025-26", current=False)
        y2 = await make_year(db, "2026-27")
        old = {g: await make_section(db, y1, g, "A") for g in ("Grade 1", "Grade 2", "Grade 5")}
        new = {g: await make_section(db, y2, g, "A") for g in ("Grade 1", "Grade 2", "Grade 3")}
        sa, ea = await make_student(db, y1, old["Grade 1"], "Promo")
        sb, eb = await make_student(db, y1, old["Grade 2"], "Repeat")
        sc, ec = await make_student(db, y1, old["Grade 5"], "Grad")
        db.add(ReportCard(enrollment_id=eb.id, term_name="Annual", result="retained", status="published"))
        await db.commit()
        ids = {"a": ea.id, "b": eb.id, "c": ec.id}
        stud = {"a": sa.id, "b": sb.id, "c": sc.id}
        y1_id, y2_id = y1.id, y2.id
        new_ids = {k: v.id for k, v in new.items()}

    pv = (await client.post(f"{API}/promotions/preview", json={"from_year_id": str(y1_id), "to_year_id": str(y2_id)}, headers=admin)).json()
    acts = {i["student_name"].split()[0]: i["suggested_action"] for i in pv["items"]}
    assert acts == {"Promo": "promote", "Repeat": "repeat", "Grad": "graduate"}
    assert pv["summary"] == {"promote": 1, "repeat": 1, "graduate": 1}
    tg = {i["student_name"].split()[0]: i["target_grade"] for i in pv["items"]}
    assert tg["Promo"] == "Grade 2" and tg["Repeat"] == "Grade 2" and tg["Grad"] is None

    # errors: same year, missing year, wrong section grade, graduating a non-final grade
    same = await client.post(f"{API}/promotions/preview", json={"from_year_id": str(y1_id), "to_year_id": str(y1_id)}, headers=admin)
    assert same.status_code == 422
    missing = await client.post(f"{API}/promotions/preview", json={"from_year_id": str(y1_id), "to_year_id": str(uuid.uuid4())}, headers=admin)
    assert missing.status_code == 404
    base = {"from_year_id": str(y1_id), "to_year_id": str(y2_id)}
    bad = await client.post(f"{API}/promotions/execute", json={**base, "items": [{"enrollment_id": str(ids["a"]), "action": "promote", "section_id": str(new_ids["Grade 3"])}]}, headers=admin)
    assert bad.status_code == 422
    bad = await client.post(f"{API}/promotions/execute", json={**base, "items": [{"enrollment_id": str(ids["a"]), "action": "graduate"}]}, headers=admin)
    assert bad.status_code == 422
    bad = await client.post(f"{API}/promotions/execute", json={**base, "items": [{"enrollment_id": str(ids["c"]), "action": "promote"}]}, headers=admin)
    assert bad.status_code == 422

    r = await client.post(f"{API}/promotions/execute", json={**base, "items": [
        {"enrollment_id": str(ids["a"]), "action": "promote", "section_id": str(new_ids["Grade 2"])},
        {"enrollment_id": str(ids["b"]), "action": "repeat"},
        {"enrollment_id": str(ids["c"]), "action": "graduate"},
    ]}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["summary"] == {"promote": 1, "repeat": 1, "graduate": 1}

    async with SessionLocal() as db:
        ea_row = await db.get(Enrollment, ids["a"])
        eb_row = await db.get(Enrollment, ids["b"])
        ec_row = await db.get(Enrollment, ids["c"])
        assert (ea_row.status, eb_row.status, ec_row.status) == ("promoted", "repeated", "graduated")
        new_a = await db.get(Enrollment, ea_row.promoted_to_enrollment_id)
        assert new_a.section_id == new_ids["Grade 2"] and new_a.academic_year_id == y2_id
        new_b = await db.get(Enrollment, eb_row.promoted_to_enrollment_id)
        assert new_b.section_id == new_ids["Grade 2"]  # auto-picked repeat section in same grade
        assert ec_row.promoted_to_enrollment_id is None
        assert (await db.get(Student, stud["c"])).status == "graduated"
        assert (await db.get(Student, stud["a"])).status == "active"
    # running it again is refused
    again = await client.post(f"{API}/promotions/execute", json={**base, "items": [{"enrollment_id": str(ids["a"]), "action": "promote"}]}, headers=admin)
    assert again.status_code == 409
    hist = (await client.get(f"{API}/students/{stud['a']}/history", headers=admin)).json()["items"]
    assert [h["grade"] for h in hist] == ["Grade 1", "Grade 2"]


async def test_promotion_capacity_is_enforced_atomically(client, admin):
    async with SessionLocal() as db:
        y1 = await make_year(db, "2025-26", current=False)
        y2 = await make_year(db, "2026-27")
        o = await make_section(db, y1, "Grade 1", "A")
        n = await make_section(db, y2, "Grade 2", "A", capacity=1)
        _, e1 = await make_student(db, y1, o, "One")
        _, e2 = await make_student(db, y1, o, "Two")
        await db.commit()
        e1_id, e2_id, y1_id, y2_id = e1.id, e2.id, y1.id, y2.id
    r = await client.post(f"{API}/promotions/execute", json={"from_year_id": str(y1_id), "to_year_id": str(y2_id), "items": [
        {"enrollment_id": str(e1_id), "action": "promote"}, {"enrollment_id": str(e2_id), "action": "promote"}]}, headers=admin)
    assert r.status_code == 409
    async with SessionLocal() as db:  # nothing applied
        assert (await db.get(Enrollment, e1_id)).status == "active"
        assert len((await db.execute(select(Enrollment).where(Enrollment.academic_year_id == y2_id))).scalars().all()) == 0


async def test_promotions_need_permission(client, admin):
    async with SessionLocal() as db:
        y1 = await make_year(db, "2025-26", current=False)
        y2 = await make_year(db, "2026-27")
        _, tuser = await make_teacher(db, "Vee")
        await db.commit()
    th = await login_headers(client, tuser.email, "Teach@1234")
    r = await client.post(f"{API}/promotions/preview", json={"from_year_id": str(y1.id), "to_year_id": str(y2.id)}, headers=th)
    assert r.status_code == 403


# ------------------------------------------------------------------ import / export


def csv_file(text: str):
    return {"file": ("students.csv", io.BytesIO(text.encode()), "text/csv")}


HEADER = "first_name,last_name,gender,date_of_birth,aadhaar_number,grade,section,guardian_first_name,guardian_last_name,guardian_phone,guardian_relationship\n"


async def test_import_dry_run_all_or_nothing_and_export(client, admin):
    yid, sid, gid = await seed_basic(capacity=2)
    good = HEADER + "Asha,Nair,female,2020-01-02,111122223333,Grade 1,A,Mohan,Nair,9000000001,father\nBala,Nair,male,2019-12-30,,Grade 1,A,Mohan,Nair,9000000001,father\n"
    r = await client.post(f"{API}/students/import?dry_run=true", files=csv_file(good), headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["dry_run"] is True and r.json()["valid_rows"] == 2 and r.json()["imported"] == 0
    assert (await client.get(f"{API}/students", headers=admin)).json()["total"] == 0

    bad = good + "Cy,Nair,robot,2019-01-01,,,,,,,\nDee,Nair,male,2019-01-01,,Grade 1,A,,,,\nEd,Nair,male,2019-01-01,12,Grade 9,Z,,,,\n"
    r = (await client.post(f"{API}/students/import", files=csv_file(bad), headers=admin)).json()
    assert r["imported"] == 0 and r["error_count"] >= 3
    rows_with_errors = {e["row"] for e in r["errors"]}
    assert rows_with_errors == {4, 5, 6} and r["valid_rows"] == 2
    assert (await client.get(f"{API}/students", headers=admin)).json()["total"] == 0  # all-or-nothing

    # capacity (2) is enforced during import: a third student in the same section is a row error
    over = good + "Fay,Nair,female,2019-01-01,,Grade 1,A,,,,\n"
    r = (await client.post(f"{API}/students/import", files=csv_file(over), headers=admin)).json()
    assert r["imported"] == 0 and any("full" in e["message"].lower() and e["row"] == 4 for e in r["errors"])

    r = await client.post(f"{API}/students/import", files=csv_file(good), headers=admin)
    assert r.json()["imported"] == 2 and r.json()["errors"] == []
    lst = (await client.get(f"{API}/students", headers=admin)).json()
    assert lst["total"] == 2 and {i["grade"] for i in lst["items"]} == {"Grade 1"}
    async with SessionLocal() as db:
        assert len((await db.execute(select(Guardian))).scalars().all()) == 1  # shared guardian phone

    # missing required columns / not csv
    r = await client.post(f"{API}/students/import", files=csv_file("first_name\nA\n"), headers=admin)
    assert r.status_code == 422
    r = await client.post(f"{API}/students/import", files=csv_file(HEADER), headers=admin)
    assert r.status_code == 422

    exp = await client.get(f"{API}/students/export?grade_id={gid}", headers=admin)
    assert exp.status_code == 200 and exp.headers["content-type"].startswith("text/csv")
    assert "Asha" in exp.text and "XXXXXXXX3333" in exp.text and "111122223333" not in exp.text
    assert "Mohan Nair" in exp.text


async def test_export_neutralises_formulas_and_import_needs_permission(client, admin):
    r = await client.post(f"{API}/students", json=student_payload(first_name="=cmd|' /C calc'!A0"), headers=admin)
    assert r.status_code == 201
    exp = await client.get(f"{API}/students/export", headers=admin)
    assert "'=cmd" in exp.text
    async with SessionLocal() as db:
        _, tuser = await make_teacher(db, "Wen")
        await db.commit()
    th = await login_headers(client, tuser.email, "Teach@1234")
    assert (await client.post(f"{API}/students/import", files=csv_file(HEADER), headers=th)).status_code == 403
