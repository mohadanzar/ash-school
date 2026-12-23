from datetime import date

from tests.conftest import auth, login

API = "/api/v1"


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200


async def test_login_and_me(client):
    data = await login(client, "admin@school.local", "Admin@12345")
    assert data["user"]["is_super_admin"] is True
    r = await client.get(f"{API}/me", headers=auth(data["access_token"]))
    assert r.status_code == 200
    assert "super_admin" in r.json()["roles"]


async def test_bad_login_and_lockout(client):
    for _ in range(5):
        r = await client.post(f"{API}/auth/login", json={"identifier": "admin@school.local", "password": "nope"})
        assert r.status_code == 401
    r = await client.post(f"{API}/auth/login", json={"identifier": "admin@school.local", "password": "Admin@12345"})
    assert r.status_code == 401  # locked


async def test_refresh_rotation_and_reuse_detection(client):
    d = await login(client, "admin@school.local", "Admin@12345")
    r1 = await client.post(f"{API}/auth/refresh", json={"refresh_token": d["refresh_token"]})
    assert r1.status_code == 200
    # reusing the old token fails and revokes the whole family
    r2 = await client.post(f"{API}/auth/refresh", json={"refresh_token": d["refresh_token"]})
    assert r2.status_code == 401
    r3 = await client.post(f"{API}/auth/refresh", json={"refresh_token": r1.json()["refresh_token"]})
    assert r3.status_code == 401


async def test_requires_auth_and_permission(client, admin):
    assert (await client.get(f"{API}/users")).status_code == 401
    # create a user with no roles: any admin endpoint is forbidden
    r = await client.post(f"{API}/users", headers=admin, json={"email": "x@school.local", "full_name": "X"})
    assert r.status_code == 201
    pw = r.json()["temporary_password"]
    d = await login(client, "x@school.local", pw)
    assert d["user"]["must_change_password"] is True
    r = await client.get(f"{API}/users", headers=auth(d["access_token"]))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


async def test_change_password(client, admin):
    r = await client.post(
        f"{API}/auth/change-password", headers=admin,
        json={"current_password": "Admin@12345", "new_password": "weak"},
    )
    assert r.status_code == 422
    r = await client.post(
        f"{API}/auth/change-password", headers=admin,
        json={"current_password": "Admin@12345", "new_password": "NewPass123"},
    )
    assert r.status_code == 200
    await login(client, "admin@school.local", "NewPass123")


async def test_academic_year_single_current(client, admin):
    ids = []
    for name, y in [("2025-26", 2025), ("2026-27", 2026)]:
        r = await client.post(
            f"{API}/academic-years", headers=admin,
            json={"name": name, "start_date": f"{y}-06-01", "end_date": f"{y + 1}-04-30"},
        )
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    assert (await client.post(f"{API}/academic-years/{ids[0]}/activate", headers=admin)).status_code == 200
    assert (await client.post(f"{API}/academic-years/{ids[1]}/activate", headers=admin)).status_code == 200
    years = (await client.get(f"{API}/academic-years", headers=admin)).json()["items"]
    assert [y["name"] for y in years if y["is_current"]] == ["2026-27"]
    # a closed year cannot be re-activated
    assert (await client.post(f"{API}/academic-years/{ids[0]}/activate", headers=admin)).status_code == 409


async def test_sections_and_grades_seed(client, admin):
    grades = (await client.get(f"{API}/grades", headers=admin)).json()["items"]
    assert [g["name"] for g in grades] == ["LKG", "UKG", "Grade 1", "Grade 2", "Grade 3", "Grade 4", "Grade 5"]
    r = await client.post(
        f"{API}/academic-years", headers=admin,
        json={"name": "2026-27", "start_date": "2026-06-01", "end_date": "2027-04-30"},
    )
    await client.post(f"{API}/academic-years/{r.json()['id']}/activate", headers=admin)
    s = await client.post(f"{API}/sections", headers=admin, json={"grade_id": grades[0]["id"], "name": "A"})
    assert s.status_code == 201, s.text
    dup = await client.post(f"{API}/sections", headers=admin, json={"grade_id": grades[0]["id"], "name": "A"})
    assert dup.status_code == 409
    # subjects per grade: LKG has no Science, Grade 1 has all seven
    lkg = (await client.get(f"{API}/grades/{grades[0]['id']}/subjects", headers=admin)).json()["items"]
    g1 = (await client.get(f"{API}/grades/{grades[2]['id']}/subjects", headers=admin)).json()["items"]
    assert sorted(i["name"] for i in lkg) == sorted(
        ["Urdu", "Tamil", "English", "Maths", "EVS", "Moral Instruction / Humanity"]
    )
    assert len(g1) == 7


async def test_staff_with_login_creates_teacher(client, admin):
    r = await client.post(
        f"{API}/staff", headers=admin,
        json={
            "first_name": "Asha", "last_name": "Rao", "phone": "9990001111", "email": "asha@school.local",
            "staff_type": "teaching", "joining_date": str(date(2024, 6, 1)),
            "create_login": True, "teacher": {"grade_ids": [1, 2]},
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["teacher_id"] and body["login"]["temporary_password"]
    d = await login(client, "asha@school.local", body["login"]["temporary_password"])
    assert "teacher" in d["user"]["roles"]
