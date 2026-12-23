from datetime import date, timedelta

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.academics.models import Period
from app.modules.administration.models import AcademicYear, Subject
from tests.factories import assign_teacher, login_headers, make_section, make_teacher, make_year

API = "/api/v1"


async def build():
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        sb = await make_section(db, year, "Grade 1", "B")
        asha, asha_u = await make_teacher(db, "Asha", grades=["Grade 1"], coordinator_of=sa)
        ben, ben_u = await make_teacher(db, "Ben", grades=["Grade 1"])
        dev, _ = await make_teacher(db, "Dev", grades=["Grade 2"])
        await assign_teacher(db, year, sa, "MAT", asha)
        subj = {s.code: s.id for s in (await db.execute(select(Subject))).scalars()}
        periods = [p.id for p in (await db.execute(select(Period).where(Period.period_type == "class").order_by(Period.sort_order))).scalars()]
        brk = (await db.execute(select(Period.id).where(Period.period_type != "class").limit(1))).scalar_one()
        await db.commit()
        return dict(sa=sa.id, sb=sb.id, asha=asha.id, ben=ben.id, dev=dev.id, asha_email=asha_u.email,
                    ben_email=ben_u.email, subj=subj, periods=periods, brk=brk)


def e(c, day, p, subj, teacher):
    return {"day_of_week": day, "period_id": c["periods"][p], "subject_id": str(c["subj"][subj]), "teacher_id": str(c[teacher])}


async def test_periods_crud(client, admin):
    r = await client.get(f"{API}/periods", headers=admin)
    assert r.status_code == 200 and len(r.json()["items"]) >= 6
    bad = await client.post(f"{API}/periods", headers=admin, json={"name": "X", "start_time": "09:10:00", "end_time": "09:20:00", "sort_order": 50})
    assert bad.status_code == 409
    ok = await client.post(f"{API}/periods", headers=admin, json={"name": "After school", "start_time": "15:00:00", "end_time": "15:40:00", "sort_order": 50})
    assert ok.status_code == 201
    pid = ok.json()["id"]
    assert (await client.patch(f"{API}/periods/{pid}", headers=admin, json={"end_time": "14:00:00"})).status_code == 422
    assert (await client.delete(f"{API}/periods/{pid}", headers=admin)).status_code == 204


async def test_weekly_timetable_validation_and_clash(client, admin):
    c = await build()
    url = f"{API}/timetable/sections/{c['sa']}"
    ok = await client.put(url, headers=admin, json={"entries": [e(c, 1, 0, "MAT", "asha"), e(c, 1, 1, "ENG", "ben")]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["total_entries"] == 2
    # ineligible grade, break slot, subject owned by another teacher
    assert (await client.put(url, headers=admin, json={"entries": [e(c, 1, 0, "ENG", "dev")]})).status_code == 422
    brk = {**e(c, 1, 0, "ENG", "ben"), "period_id": c["brk"]}
    assert (await client.put(url, headers=admin, json={"entries": [brk]})).status_code == 422
    assert (await client.put(url, headers=admin, json={"entries": [e(c, 1, 0, "MAT", "ben")]})).status_code == 422
    # duplicate slot in payload
    assert (await client.put(url, headers=admin, json={"entries": [e(c, 1, 0, "ENG", "ben"), e(c, 1, 0, "EVS", "ben")]})).status_code == 422
    # Ben already in section A Mon P2, so he clashes in B
    clash = await client.put(f"{API}/timetable/sections/{c['sb']}", headers=admin, json={"entries": [e(c, 1, 1, "ENG", "ben")]})
    assert clash.status_code == 409
    # failed replace left A untouched
    assert (await client.get(url, headers=admin)).json()["total_entries"] == 2


async def test_entries_teacher_view_and_scope(client, admin):
    c = await build()
    r = await client.post(f"{API}/timetable/entries", headers=admin, json={"section_id": str(c["sa"]), **e(c, 2, 0, "MAT", "asha")})
    assert r.status_code == 201
    eid = r.json()["id"]
    dup = await client.post(f"{API}/timetable/entries", headers=admin, json={"section_id": str(c["sa"]), **e(c, 2, 0, "ENG", "ben")})
    assert dup.status_code == 409
    up = await client.patch(f"{API}/timetable/entries/{eid}", headers=admin, json={"room": "R1"})
    assert up.json()["room"] == "R1"
    ah = await login_headers(client, c["asha_email"], "Teach@1234")
    mine = await client.get(f"{API}/timetable/teachers/{c['asha']}", headers=ah)
    assert mine.status_code == 200 and mine.json()["total_entries"] == 1
    assert (await client.get(f"{API}/timetable/teachers/{c['ben']}", headers=ah)).status_code == 403
    assert (await client.post(f"{API}/timetable/entries", headers=ah, json={"section_id": str(c["sa"]), **e(c, 3, 0, "MAT", "asha")})).status_code == 403
    assert (await client.delete(f"{API}/timetable/entries/{eid}", headers=admin)).status_code == 204


async def test_substitution_and_free_teachers(client, admin):
    c = await build()
    r = await client.post(f"{API}/timetable/entries", headers=admin, json={"section_id": str(c["sa"]), **e(c, 1, 0, "MAT", "asha")})
    eid = r.json()["id"]
    monday = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)
    free = await client.get(f"{API}/timetable/free-teachers?date={monday}&period_id={c['periods'][0]}", headers=admin)
    names = [i["name"] for i in free.json()["items"]]
    assert not any(n.startswith("Asha") for n in names) and any(n.startswith("Ben") for n in names)
    body = {"timetable_entry_id": eid, "date": str(monday), "substitute_teacher_id": str(c["ben"]), "reason": "Sick"}
    assert (await client.post(f"{API}/timetable/substitutions", headers=admin, json={**body, "date": str(monday + timedelta(days=1))})).status_code == 422
    assert (await client.post(f"{API}/timetable/substitutions", headers=admin, json={**body, "substitute_teacher_id": str(c["dev"])})).status_code == 422
    ok = await client.post(f"{API}/timetable/substitutions", headers=admin, json=body)
    assert ok.status_code == 201
    free = await client.get(f"{API}/timetable/free-teachers?date={monday}&period_id={c['periods'][0]}", headers=admin)
    names = [i["name"] for i in free.json()["items"]]
    assert any(n.startswith("Asha") for n in names) and not any(n.startswith("Ben") for n in names)
    bh = await login_headers(client, c["ben_email"], "Teach@1234")
    tt = await client.get(f"{API}/teachers/me/timetable?week={monday}", headers=bh)
    assert tt.status_code == 200 and "covering" in str(tt.json())
    assert (await client.delete(f"{API}/timetable/substitutions/{ok.json()['id']}", headers=admin)).status_code == 204


async def test_parent_sees_only_childs_section_timetable(client):
    from tests.factories import make_guardian, make_student
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        sb = await make_section(db, year, "Grade 1", "B")
        s, _ = await make_student(db, year, sa, "Ravi")
        await make_guardian(db, s, "p1@school.local")
        await db.commit()
        a, b = sa.id, sb.id
    ph = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/timetable/sections/{a}", headers=ph)).status_code == 200
    assert (await client.get(f"{API}/timetable/sections/{b}", headers=ph)).status_code == 403
