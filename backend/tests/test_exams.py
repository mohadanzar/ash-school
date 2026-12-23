from datetime import date

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.administration.models import Grade, Subject
from app.modules.communication.models import Notification
from tests.factories import assign_teacher, login_headers, make_guardian, make_section, make_student, make_teacher, make_year

API = "/api/v1"


async def build():
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        asha, asha_u = await make_teacher(db, "Asha", grades=["Grade 1"], coordinator_of=sa)
        ben, ben_u = await make_teacher(db, "Ben", grades=["Grade 1"])
        subj = {s.code: s.id for s in (await db.execute(select(Subject))).scalars()}
        await assign_teacher(db, year, sa, "MAT", asha)
        await assign_teacher(db, year, sa, "ENG", ben)
        studs = [await make_student(db, year, sa, n) for n in ("Ravi", "Sita", "Tom")]
        await make_guardian(db, studs[0][0], "p1@school.local")
        await make_guardian(db, studs[1][0], "p2@school.local")
        g1 = (await db.execute(select(Grade).where(Grade.name == "Grade 1"))).scalar_one().id
        await db.commit()
        return dict(sa=str(sa.id), g1=g1, mat=str(subj["MAT"]), eng=str(subj["ENG"]), asha=asha_u.email,
                    ben=ben_u.email, enr=[str(e.id) for _, e in studs], stud=[str(s.id) for s, _ in studs])


async def setup_exam(client, admin, c):
    r = await client.post(f"{API}/exams", headers=admin, json={"exam_type_id": 1, "grade_id": c["g1"], "name": "Term 1"})
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    r = await client.put(f"{API}/exams/{eid}/subjects", headers=admin, json={"items": [
        {"subject_id": c["mat"], "max_marks": 100, "pass_marks": 35},
        {"subject_id": c["eng"], "max_marks": 50, "pass_marks": 18}]})
    assert r.status_code == 200, r.text
    subs = {s["subject"]: s["id"] for s in r.json()["subjects"]}
    return eid, subs


async def test_grading_scheme_validation(client, admin):
    bad = {"name": "Bad", "bands": [{"grade_code": "A", "min_percent": 0, "max_percent": 60},
                                    {"grade_code": "B", "min_percent": 50, "max_percent": 100}]}
    assert (await client.post(f"{API}/grading-schemes", headers=admin, json=bad)).status_code == 422
    gap = {"name": "Gap", "bands": [{"grade_code": "A", "min_percent": 0, "max_percent": 50}]}
    assert (await client.post(f"{API}/grading-schemes", headers=admin, json=gap)).status_code == 422
    ok = {"name": "Pass/Fail", "bands": [{"grade_code": "F", "min_percent": 0, "max_percent": 34.99},
                                         {"grade_code": "P", "min_percent": 35, "max_percent": 100}]}
    assert (await client.post(f"{API}/grading-schemes", headers=admin, json=ok)).status_code == 201
    assert len((await client.get(f"{API}/grading-schemes", headers=admin)).json()["items"]) == 2


async def test_exam_flow_marks_publish_results(client, admin):
    c = await build()
    eid, subs = await setup_exam(client, admin, c)
    ah = await login_headers(client, c["asha"], "Teach@1234")
    bh = await login_headers(client, c["ben"], "Teach@1234")
    mat = f"{API}/exams/{eid}/subjects/{subs['Maths']}/marks"
    # not open yet
    items = [{"enrollment_id": c["enr"][0], "marks_obtained": 90}]
    assert (await client.put(mat, headers=ah, json={"items": items})).status_code == 409
    assert (await client.post(f"{API}/exams/{eid}/open-marks-entry", headers=admin)).status_code == 200
    # subject-teacher scoping
    assert (await client.put(mat, headers=bh, json={"items": items})).status_code == 403
    over = [{"enrollment_id": c["enr"][0], "marks_obtained": 101}]
    assert (await client.put(mat, headers=ah, json={"items": over})).status_code == 422
    r = await client.put(mat, headers=ah, json={"items": [
        {"enrollment_id": c["enr"][0], "marks_obtained": 95}, {"enrollment_id": c["enr"][1], "marks_obtained": 60},
        {"enrollment_id": c["enr"][2], "is_absent": True}]})
    assert r.status_code == 200, r.text
    sheet = (await client.get(f"{mat}?section_id={c['sa']}", headers=ah)).json()
    assert sheet["items"][0]["grade_code"] == "A1" and sheet["items"][2]["is_absent"] is True
    # incomplete: English missing
    assert (await client.post(f"{API}/exams/{eid}/publish", headers=admin)).status_code == 409
    eng = f"{API}/exams/{eid}/subjects/{subs['English']}/marks"
    assert (await client.put(eng, headers=bh, json={"items": [
        {"enrollment_id": c["enr"][0], "marks_obtained": 45}, {"enrollment_id": c["enr"][1], "marks_obtained": 10},
        {"enrollment_id": c["enr"][2], "is_absent": True}]})).status_code == 200
    ph = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/students/{c['stud'][0]}/results", headers=ph)).json()["items"] == []
    assert (await client.post(f"{API}/exams/{eid}/publish", headers=admin)).status_code == 200
    async with SessionLocal() as db:
        n = (await db.execute(select(Notification).where(Notification.type == "result"))).scalars().all()
    assert n and not any(x.channel == "sms" for x in n)
    # locked after publish
    assert (await client.put(mat, headers=ah, json={"items": items})).status_code == 409
    res = (await client.get(f"{API}/exams/{eid}/results?section_id={c['sa']}", headers=ah)).json()["items"]
    assert [r["name"].split()[0] for r in res] == ["Ravi", "Sita", "Tom"]
    assert [r["rank"] for r in res] == [1, 2, 3]
    assert res[0]["total"] == 140 and res[0]["result"] == "pass"
    assert res[1]["result"] == "fail"  # English 10 < 18
    mine = (await client.get(f"{API}/students/{c['stud'][0]}/results", headers=ph)).json()["items"]
    assert len(mine) == 1 and mine[0]["rank"] == 1
    assert (await client.get(f"{API}/students/{c['stud'][1]}/results", headers=ph)).status_code == 403
    assert (await client.get(f"{API}/exams/{eid}/results?section_id={c['sa']}", headers=ph)).status_code == 403
    # unlock needs reason and is audited
    assert (await client.post(f"{API}/exams/{eid}/unlock", headers=admin, json={"reason": "x"})).status_code == 422
    assert (await client.post(f"{API}/exams/{eid}/unlock", headers=admin, json={"reason": "Fix typo"})).status_code == 200


async def test_exam_subject_rules(client, admin):
    c = await build()
    eid, subs = await setup_exam(client, admin, c)
    # LKG-only style check: subject not in grade is rejected (use random id)
    import uuid
    r = await client.put(f"{API}/exams/{eid}/subjects", headers=admin,
                         json={"items": [{"subject_id": str(uuid.uuid4()), "max_marks": 10}]})
    assert r.status_code == 422
    r = await client.put(f"{API}/exams/{eid}/subjects", headers=admin,
                         json={"items": [{"subject_id": c["mat"], "max_marks": 10, "pass_marks": 20}]})
    assert r.status_code == 422
    sched = (await client.get(f"{API}/exams/{eid}/schedule", headers=admin)).json()
    assert sched["status"] == "scheduled" and len(sched["subjects"]) == 2
