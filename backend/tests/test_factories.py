from app.core.database import SessionLocal
from tests.factories import (assign_teacher, login_headers, make_guardian, make_section,
                             make_staff_user, make_student, make_teacher, make_year)


async def test_factories_and_scoped_me(client):
    async with SessionLocal() as db:
        year = await make_year(db)
        sec = await make_section(db, year, "Grade 1", "A")
        t, _ = await make_teacher(db, "Asha", grades=["Grade 1"], coordinator_of=sec)
        await assign_teacher(db, year, sec, "ENG", t)
        s, e = await make_student(db, year, sec, "Ravi")
        await make_guardian(db, s, "p1@school.local")
        await make_staff_user(db, "accountant", "acc@school.local")
        await db.commit()
    th = await login_headers(client, "asha@school.local", "Teach@1234")
    me = (await client.get("/api/v1/me", headers=th)).json()
    assert "class_coordinator" in me["roles"] and me["coordinator_section"]["section"] == "Grade 1 A"
    ph = await login_headers(client, "p1@school.local", "Parent@123")
    kids = (await client.get("/api/v1/me", headers=ph)).json()["children"]
    assert kids[0]["name"] == "Ravi Kumar" and kids[0]["class"] == "Grade 1 A"
    ah = await login_headers(client, "acc@school.local", "Staff@1234")
    assert (await client.get("/api/v1/me", headers=ah)).status_code == 200
