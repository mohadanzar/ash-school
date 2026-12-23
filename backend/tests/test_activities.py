from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.activities.models import Sport
from app.modules.administration.models import Grade
from tests.factories import login_headers, make_guardian, make_section, make_student, make_teacher, make_year

API = "/api/v1"


async def build():
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        sb = await make_section(db, year, "Grade 2", "A")
        asha, asha_u = await make_teacher(db, "Asha", grades=["Grade 1"], coordinator_of=sa)
        dev, dev_u = await make_teacher(db, "Dev", grades=["Grade 2"], coordinator_of=sb)
        coach, coach_u = await make_teacher(db, "Coach", grades=["Grade 1", "Grade 2"], category="specialist")
        from app.modules.administration.models import Role, UserRole
        rid = (await db.execute(select(Role.id).where(Role.name == "specialist"))).scalar_one()
        db.add(UserRole(user_id=coach_u.id, role_id=rid))
        studs = [await make_student(db, year, sa, n) for n in ("Ravi", "Sita", "Tom")]
        u, ue = await make_student(db, year, sb, "Uma")
        await make_guardian(db, studs[0][0], "p1@school.local")
        await make_guardian(db, u, "p2@school.local")
        g1 = (await db.execute(select(Grade).where(Grade.name == "Grade 1"))).scalar_one().id
        g2 = (await db.execute(select(Grade).where(Grade.name == "Grade 2"))).scalar_one().id
        sport = (await db.execute(select(Sport).where(Sport.name == "Running"))).scalar_one_or_none() or (await db.execute(select(Sport).limit(1))).scalar_one()
        await db.commit()
        return dict(sa=str(sa.id), g1=g1, g2=g2, sport=sport.id, asha=asha_u.email, dev=dev_u.email, coach=coach_u.email,
                    enr=[str(e.id) for _, e in studs], stud=[str(s.id) for s, _ in studs], uma_enr=str(ue.id),
                    uma=str(u.id))


async def make_event(client, admin, c, **kw):
    body = {"category_id": 1, "event_type": "sports_day", "title": "Sports Day", "eligible_grade_ids": [c["g1"]],
            "start_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(), **kw}
    r = await client.post(f"{API}/events", headers=admin, json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_sports_day_flow(client, admin):
    c = await build()
    eid = await make_event(client, admin, c)
    assert (await client.patch(f"{API}/events/{eid}", headers=admin, json={"status": "completed"})).status_code == 409
    await client.patch(f"{API}/events/{eid}", headers=admin, json={"status": "open"})
    # wrong grade for item
    assert (await client.post(f"{API}/events/{eid}/sport-items", headers=admin, json={"sport_id": c["sport"], "grade_id": c["g2"]})).status_code == 422
    it = await client.post(f"{API}/events/{eid}/sport-items", headers=admin, json={"sport_id": c["sport"], "grade_id": c["g1"], "max_participants": 2})
    assert it.status_code == 201
    item = it.json()["id"]
    assert (await client.post(f"{API}/events/{eid}/sport-items", headers=admin, json={"sport_id": c["sport"], "grade_id": c["g1"]})).status_code == 409
    ah = await login_headers(client, c["asha"], "Teach@1234")
    dh = await login_headers(client, c["dev"], "Teach@1234")
    reg = {"enrollment_ids": c["enr"][:2], "sport_item_id": item}
    assert (await client.post(f"{API}/events/{eid}/register", headers=dh, json=reg)).status_code == 403
    r = await client.post(f"{API}/events/{eid}/register", headers=ah, json=reg)
    assert r.json() == {"registered": 2, "already_registered": 0}
    assert (await client.post(f"{API}/events/{eid}/register", headers=ah, json=reg)).json()["already_registered"] == 2
    assert (await client.post(f"{API}/events/{eid}/register", headers=ah, json={"enrollment_ids": [c["enr"][2]], "sport_item_id": item})).status_code == 409  # full
    assert (await client.post(f"{API}/events/{eid}/register", headers=admin, json={"enrollment_ids": [c["uma_enr"]], "sport_item_id": item})).status_code == 422
    parts = (await client.get(f"{API}/events/{eid}/participants", headers=ah)).json()["items"]
    assert len(parts) == 2
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    assert [p["name"] for p in (await client.get(f"{API}/events/{eid}/participants", headers=p1)).json()["items"]] == ["Ravi Kumar"]
    # results need the event started
    res = {"items": [{"participant_id": parts[0]["id"], "result_position": 1, "score": 9.5}, {"participant_id": parts[1]["id"], "result_position": 2}]}
    assert (await client.put(f"{API}/events/{eid}/results", headers=admin, json=res)).status_code == 409
    await client.patch(f"{API}/events/{eid}", headers=admin, json={"status": "ongoing"})
    assert (await client.post(f"{API}/events/{eid}/register", headers=ah, json={"enrollment_ids": [c["enr"][2]]})).status_code == 409
    dup = {"items": [{"participant_id": parts[0]["id"], "result_position": 1}, {"participant_id": parts[1]["id"], "result_position": 1}]}
    assert (await client.put(f"{API}/events/{eid}/results", headers=admin, json=dup)).status_code == 422
    ok = await client.put(f"{API}/events/{eid}/results", headers=admin, json=res)
    assert ok.json() == {"updated": 2, "achievements_created": 2}
    lb = (await client.get(f"{API}/events/{eid}/leaderboard", headers=ah)).json()["categories"][0]["winners"]
    assert [w["position"] for w in lb] == [1, 2]
    ach = (await client.get(f"{API}/students/{parts[0]['student_id']}/achievements", headers=admin)).json()["items"]
    assert len(ach) == 1 and ach[0]["position"] in ("1st", "2nd")
    assert (await client.get(f"{API}/students/{c['stud'][1]}/achievements", headers=p1)).status_code == 403
    assert (await client.get(f"{API}/events/{eid}", headers=admin)).json()["participant_count"] == 2
    assert (await client.patch(f"{API}/events/{eid}", headers=admin, json={"status": "completed"})).status_code == 200
    assert (await client.patch(f"{API}/events/{eid}", headers=admin, json={"title": "New"})).status_code == 409


async def test_parent_event_visibility_and_catalogue(client, admin):
    c = await build()
    e1 = await make_event(client, admin, c)
    await client.patch(f"{API}/events/{e1}", headers=admin, json={"status": "open"})
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    p2 = await login_headers(client, "p2@school.local", "Parent@123")
    assert (await client.get(f"{API}/events", headers=p1)).json()["total"] == 1
    assert (await client.get(f"{API}/events", headers=p2)).json()["total"] == 0  # Grade 2 not eligible
    assert (await client.post(f"{API}/sports", headers=p1, json={"name": "Chess"})).status_code == 403
    assert (await client.post(f"{API}/sports", headers=admin, json={"name": "Chess"})).status_code == 201
    assert (await client.post(f"{API}/sports", headers=admin, json={"name": "chess"})).status_code == 409
    assert len((await client.get(f"{API}/activity-categories", headers=p1)).json()["items"]) >= 2


async def test_science_projects(client, admin):
    c = await build()
    eid = await make_event(client, admin, c, event_type="science_day", title="Science Day")
    ah = await login_headers(client, c["asha"], "Teach@1234")
    r = await client.post(f"{API}/events/{eid}/science-projects", headers=ah, json={"title": "Volcano", "enrollment_ids": c["enr"][:2]})
    assert r.status_code == 201 and len(r.json()["members"]) == 2
    pid = r.json()["id"]
    assert (await client.post(f"{API}/events/{eid}/science-projects", headers=ah, json={"title": "X", "enrollment_ids": [c["uma_enr"]]})).status_code in (403, 422)
    assert (await client.patch(f"{API}/science-projects/{pid}", headers=ah, json={"score": 90})).status_code == 403
    up = await client.patch(f"{API}/science-projects/{pid}", headers=admin, json={"score": 90, "award": "Best model"})
    assert up.json()["award"] == "Best model"
    assert (await client.get(f"{API}/events/{eid}/science-projects", headers=ah)).json()["items"][0]["score"] == 90


async def test_talent_and_fitness(client, admin):
    c = await build()
    ch = await login_headers(client, c["coach"], "Teach@1234")
    ah = await login_headers(client, c["asha"], "Teach@1234")
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    url = f"{API}/students/{c['stud'][0]}/talent-profiles/{c['sport']}"
    assert (await client.put(url, headers=ah, json={"skill_level": "advanced"})).status_code == 403
    r = await client.put(url, headers=ch, json={"skill_level": "advanced", "rating": 8, "recommended_for_training": True})
    assert r.status_code == 200
    assert (await client.put(url, headers=ch, json={"skill_level": "elite", "rating": 9})).json()["skill_level"] == "elite"
    await client.put(f"{API}/students/{c['stud'][1]}/talent-profiles/{c['sport']}", headers=ch, json={"skill_level": "beginner"})
    found = (await client.get(f"{API}/talent/sports?grade_id={c['g1']}", headers=ah)).json()["items"]
    assert [f["name"] for f in found] == ["Ravi Kumar"]
    assert (await client.get(f"{API}/talent/sports?min_level=beginner", headers=ah)).json()["items"].__len__() == 2
    assert (await client.get(f"{API}/talent/sports", headers=p1)).status_code == 403
    assert (await client.get(f"{API}/students/{c['stud'][0]}/talent-profiles", headers=p1)).status_code == 200
    assert (await client.get(f"{API}/students/{c['stud'][1]}/talent-profiles", headers=p1)).status_code == 403
    fit = f"{API}/students/{c['stud'][0]}/fitness"
    assert (await client.post(fit, headers=ch, json={})).status_code == 422
    assert (await client.post(fit, headers=ch, json={"height_cm": 110, "weight_kg": 19.5, "endurance_score": 7})).status_code == 201
    assert (await client.post(fit, headers=ch, json={"height_cm": 110, "recorded_on": str(date.today() + timedelta(days=1))})).status_code == 422
    assert len((await client.get(fit, headers=p1)).json()["items"]) == 1
    assert (await client.post(fit, headers=ah, json={"height_cm": 110})).status_code == 403
