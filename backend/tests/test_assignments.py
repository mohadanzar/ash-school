import io
from datetime import date, timedelta

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.administration.models import Subject
from app.modules.communication.models import Notification
from tests.factories import assign_teacher, login_headers, make_guardian, make_section, make_student, make_teacher, make_year

API = "/api/v1"


async def build():
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        sb = await make_section(db, year, "Grade 1", "B")
        asha, asha_u = await make_teacher(db, "Asha", grades=["Grade 1"])
        ben, ben_u = await make_teacher(db, "Ben", grades=["Grade 1"])
        await assign_teacher(db, year, sa, "MAT", asha)
        await assign_teacher(db, year, sb, "MAT", ben)
        s1, e1 = await make_student(db, year, sa, "Ravi")
        s2, e2 = await make_student(db, year, sa, "Sita")
        s3, _ = await make_student(db, year, sb, "Uma")
        await make_guardian(db, s1, "p1@school.local")
        await make_guardian(db, s3, "p3@school.local")
        mat = (await db.execute(select(Subject).where(Subject.code == "MAT"))).scalar_one()
        await db.commit()
        return dict(sa=str(sa.id), sb=str(sb.id), mat=str(mat.id), asha=asha_u.email, ben=ben_u.email,
                    e1=str(e1.id), e2=str(e2.id), s1=str(s1.id), s2=str(s2.id), s3=str(s3.id))


def body(c, section="sa", **kw):
    return {"section_id": c[section], "subject_id": c["mat"], "title": "Count to 20",
            "due_date": str(date.today() + timedelta(days=3)), "max_marks": 10, **kw}


async def test_create_scope_publish_and_notify(client):
    c = await build()
    ah = await login_headers(client, c["asha"], "Teach@1234")
    assert (await client.post(f"{API}/assignments", headers=ah, json=body(c, "sb"))).status_code == 403
    r = await client.post(f"{API}/assignments", headers=ah, json=body(c))
    assert r.status_code == 201 and r.json()["status"] == "draft"
    aid = r.json()["id"]
    ph = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/assignments", headers=ph)).json()["total"] == 0
    assert (await client.get(f"{API}/assignments/{aid}", headers=ph)).status_code == 404
    pub = await client.post(f"{API}/assignments/{aid}/publish", headers=ah)
    assert pub.status_code == 200 and pub.json()["status"] == "published"
    assert (await client.post(f"{API}/assignments/{aid}/publish", headers=ah)).status_code == 409
    async with SessionLocal() as db:
        n = (await db.execute(select(Notification).where(Notification.type == "assignment"))).scalars().all()
    assert n and not any(x.channel == "sms" for x in n)
    assert (await client.get(f"{API}/assignments", headers=ph)).json()["total"] == 1
    p3 = await login_headers(client, "p3@school.local", "Parent@123")
    assert (await client.get(f"{API}/assignments/{aid}", headers=p3)).status_code == 404
    bh = await login_headers(client, c["ben"], "Teach@1234")
    assert (await client.get(f"{API}/assignments/{aid}", headers=bh)).status_code == 403
    assert (await client.patch(f"{API}/assignments/{aid}", headers=bh, json={"title": "Hacked"})).status_code == 403
    past = await client.post(f"{API}/assignments", headers=ah, json=body(c, due_date=str(date.today() - timedelta(days=1))))
    assert past.status_code == 422


async def test_grading_and_parent_submit(client):
    c = await build()
    ah = await login_headers(client, c["asha"], "Teach@1234")
    aid = (await client.post(f"{API}/assignments", headers=ah, json=body(c, publish=True))).json()["id"]
    ph = await login_headers(client, "p1@school.local", "Parent@123")
    files = {"file": ("work.pdf", io.BytesIO(b"%PDF-1.4 x"), "application/pdf")}
    r = await client.post(f"{API}/assignments/{aid}/submit", headers=ph, data={"student_id": c["s1"]}, files=files)
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    files = {"file": ("work.pdf", io.BytesIO(b"x"), "application/pdf")}
    assert (await client.post(f"{API}/assignments/{aid}/submit", headers=ph, data={"student_id": c["s2"]}, files=files)).status_code == 403
    subs = (await client.get(f"{API}/assignments/{aid}/submissions", headers=ph)).json()
    assert subs["total"] == 1
    subs = (await client.get(f"{API}/assignments/{aid}/submissions", headers=ah)).json()
    assert subs["total"] == 2 and subs["completed"] == 1
    over = await client.put(f"{API}/assignments/{aid}/submissions", headers=ah,
                            json={"items": [{"enrollment_id": c["e1"], "status": "checked", "marks_obtained": 11}]})
    assert over.status_code == 422
    ok = await client.put(f"{API}/assignments/{aid}/submissions", headers=ah,
                          json={"items": [{"enrollment_id": c["e1"], "status": "checked", "marks_obtained": 9, "teacher_feedback": "Good"}]})
    assert ok.status_code == 200
    subs = (await client.get(f"{API}/assignments/{aid}/submissions", headers=ah)).json()
    assert subs["items"][0]["marks_obtained"] == 9.0 or float(subs["items"][0]["marks_obtained"]) == 9.0
    files = {"file": ("w.pdf", io.BytesIO(b"x"), "application/pdf")}
    assert (await client.post(f"{API}/assignments/{aid}/submit", headers=ph, data={"student_id": c["s1"]}, files=files)).status_code == 409


async def test_study_materials(client, admin):
    c = await build()
    ah = await login_headers(client, c["asha"], "Teach@1234")
    async with SessionLocal() as db:
        from app.modules.administration.models import Grade
        g1 = (await db.execute(select(Grade).where(Grade.name == "Grade 1"))).scalar_one().id
        g2 = (await db.execute(select(Grade).where(Grade.name == "Grade 2"))).scalar_one().id
    m = {"grade_id": g1, "subject_id": c["mat"], "title": "Numbers", "external_url": "https://example.com/n"}
    assert (await client.post(f"{API}/study-materials", headers=ah, json={**m, "external_url": None})).status_code == 422
    r = await client.post(f"{API}/study-materials", headers=ah, json=m)
    assert r.status_code == 201
    await client.post(f"{API}/study-materials", headers=ah, json={**m, "grade_id": g2, "title": "Grade2 only"})
    ph = await login_headers(client, "p1@school.local", "Parent@123")
    items = (await client.get(f"{API}/study-materials", headers=ph)).json()["items"]
    assert [i["title"] for i in items] == ["Numbers"]
    bh = await login_headers(client, c["ben"], "Teach@1234")
    assert (await client.delete(f"{API}/study-materials/{r.json()['id']}", headers=bh)).status_code == 403
    assert (await client.delete(f"{API}/study-materials/{r.json()['id']}", headers=ah)).status_code == 204
