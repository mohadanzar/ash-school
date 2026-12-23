from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.communication.models import Notification
from app.modules.students.models import Guardian, StudentGuardian
from tests.factories import assign_teacher, login_headers, make_guardian, make_section, make_student, make_teacher, make_year

API = "/api/v1"


async def build():
    async with SessionLocal() as db:
        year = await make_year(db)
        sa = await make_section(db, year, "Grade 1", "A")
        sb = await make_section(db, year, "Grade 2", "A")
        asha, asha_u = await make_teacher(db, "Asha", grades=["Grade 1"], coordinator_of=sa)
        dev, dev_u = await make_teacher(db, "Dev", grades=["Grade 2"], coordinator_of=sb)
        s1, _ = await make_student(db, year, sa, "Ravi")
        s2, _ = await make_student(db, year, sb, "Uma")
        await make_guardian(db, s1, "p1@school.local")
        await make_guardian(db, s2, "p2@school.local")
        nl = Guardian(first_name="No", last_name="Login", phone="9111111111", email="nologin@example.com")
        db.add(nl)
        await db.flush()
        db.add(StudentGuardian(student_id=s1.id, guardian_id=nl.id, relationship="father", is_primary=False))
        from app.modules.administration.models import Grade
        g1 = (await db.execute(select(Grade).where(Grade.name == "Grade 1"))).scalar_one().id
        await db.commit()
        return dict(sa=str(sa.id), sb=str(sb.id), g1=g1, asha=asha_u.email, dev=dev_u.email, asha_t=str(asha.id),
                    dev_t=str(dev.id), s1=str(s1.id), s2=str(s2.id))


async def test_announcement_audience_and_delivery(client, admin):
    c = await build()
    r = await client.post(f"{API}/announcements", headers=admin, json={
        "title": "Grade 1 picnic", "body": "Friday", "audience_type": "grade", "grade_ids": [c["g1"]], "category": "event"})
    assert r.status_code == 201
    aid = r.json()["id"]
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    p2 = await login_headers(client, "p2@school.local", "Parent@123")
    assert (await client.get(f"{API}/announcements", headers=p1)).json()["total"] == 0  # draft
    pub = await client.post(f"{API}/announcements/{aid}/publish", headers=admin)
    assert pub.status_code == 200 and pub.json()["status"] == "published"
    async with SessionLocal() as db:
        rows = (await db.execute(select(Notification).where(Notification.type == "announcement"))).scalars().all()
    chans = sorted((n.channel, n.recipient or "") for n in rows)
    assert ("email", "nologin@example.com") in chans and not any(n.channel == "sms" for n in rows)
    in_app_users = {n.user_id for n in rows if n.channel == "in_app"}
    assert len(in_app_users) == 2  # Ravi's parent + Asha (Grade 1 coordinator); not Grade 2 people
    assert (await client.get(f"{API}/announcements", headers=p1)).json()["total"] == 1
    assert (await client.get(f"{API}/announcements", headers=p2)).json()["total"] == 0
    assert (await client.post(f"{API}/announcements/{aid}/read", headers=p2)).status_code == 404
    assert (await client.post(f"{API}/announcements/{aid}/read", headers=p1)).status_code == 204
    st = (await client.get(f"{API}/announcements/{aid}/stats", headers=admin)).json()
    assert st["read"] == 1 and st["audience_users"] == 2
    assert (await client.get(f"{API}/announcements/{aid}/stats", headers=p1)).status_code in (403, 404)
    assert (await client.patch(f"{API}/announcements/{aid}", headers=admin, json={"title": "xyz"})).status_code == 409
    assert (await client.post(f"{API}/announcements", headers=p1, json={"title": "No", "body": "x"})).status_code == 403


async def test_schedule_publish_due(client, admin):
    await build()
    soon = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    aid = (await client.post(f"{API}/announcements", headers=admin, json={"title": "Later", "body": "x"})).json()["id"]
    r = await client.post(f"{API}/announcements/{aid}/publish", headers=admin, json={"publish_at": soon})
    assert r.json()["status"] == "scheduled"
    from app.modules.communication.announcements import publish_due
    from app.modules.communication.models import Announcement
    async with SessionLocal() as db:
        assert await publish_due(db) == 0
        a = await db.get(Announcement, __import__("uuid").UUID(aid))
        a.publish_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()
    async with SessionLocal() as db:
        assert await publish_due(db) == 1
        await db.commit()
    assert (await client.get(f"{API}/announcements?status=published", headers=admin)).json()["total"] == 1


async def test_notifications_inbox_and_prefs(client, admin):
    await build()
    aid = (await client.post(f"{API}/announcements", headers=admin, json={"title": "Hi", "body": "x", "audience_type": "parents"})).json()["id"]
    await client.post(f"{API}/announcements/{aid}/publish", headers=admin)
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    inbox = (await client.get(f"{API}/notifications?status=unread", headers=p1)).json()
    assert inbox["unread_count"] == 1 and inbox["items"][0]["title"] == "Hi"
    nid = inbox["items"][0]["id"]
    assert (await client.post(f"{API}/notifications/{nid}/read", headers=p1)).status_code == 204
    assert (await client.get(f"{API}/notifications?status=unread", headers=p1)).json()["total"] == 0
    p2 = await login_headers(client, "p2@school.local", "Parent@123")
    assert (await client.post(f"{API}/notifications/{nid}/read", headers=p2)).status_code == 404
    assert (await client.post(f"{API}/notifications/read-all", headers=p2)).status_code == 204
    bad = await client.put(f"{API}/notifications/preferences", headers=p1, json={"items": [{"notification_type": "announcement", "channel": "email", "enabled": False}]})
    assert bad.status_code == 422
    sms = await client.put(f"{API}/notifications/preferences", headers=p1, json={"items": [{"notification_type": "message", "channel": "sms", "enabled": True}]})
    assert sms.status_code == 422
    ok = await client.put(f"{API}/notifications/preferences", headers=p1, json={"items": [{"notification_type": "absence", "channel": "email", "enabled": False}]})
    assert ok.status_code == 200 and ok.json()["items"][0]["enabled"] is False


async def test_messages_and_meetings(client):
    c = await build()
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    ah = await login_headers(client, c["asha"], "Teach@1234")
    dh = await login_headers(client, c["dev"], "Teach@1234")
    # wrong teacher / wrong child
    assert (await client.post(f"{API}/messages/threads", headers=p1, json={"student_id": c["s1"], "teacher_id": c["dev_t"], "body": "hi"})).status_code == 422
    assert (await client.post(f"{API}/messages/threads", headers=p1, json={"student_id": c["s2"], "teacher_id": c["dev_t"], "body": "hi"})).status_code == 403
    t = await client.post(f"{API}/messages/threads", headers=p1, json={"student_id": c["s1"], "teacher_id": c["asha_t"], "subject": "Homework", "body": "Question"})
    assert t.status_code == 201
    tid = t.json()["id"]
    threads = (await client.get(f"{API}/messages/threads", headers=ah)).json()["items"]
    assert threads[0]["unread"] == 1 and threads[0]["student"].startswith("Ravi")
    assert (await client.get(f"{API}/messages/threads/{tid}", headers=dh)).status_code == 404
    assert (await client.post(f"{API}/messages/threads/{tid}/messages", headers=ah, json={"body": "Answer"})).status_code == 201
    assert (await client.post(f"{API}/messages/threads/{tid}/read", headers=ah)).status_code == 204
    assert (await client.get(f"{API}/messages/threads", headers=ah)).json()["items"][0]["unread"] == 0
    assert (await client.get(f"{API}/messages/threads", headers=p1)).json()["items"][0]["unread"] == 1
    again = await client.post(f"{API}/messages/threads", headers=p1, json={"student_id": c["s1"], "teacher_id": c["asha_t"], "body": "More"})
    assert again.json()["id"] == tid
    assert len((await client.get(f"{API}/messages/threads/{tid}", headers=p1)).json()["messages"]) == 3
    # teacher can start a thread too
    t2 = await client.post(f"{API}/messages/threads", headers=dh, json={"student_id": c["s2"], "body": "Hello parent"})
    assert t2.status_code == 201
    # meetings
    slot = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    m = await client.post(f"{API}/meetings", headers=p1, json={"student_id": c["s1"], "teacher_id": c["asha_t"], "requested_slot": slot, "purpose": "Progress"})
    assert m.status_code == 201
    mid = m.json()["id"]
    assert (await client.post(f"{API}/meetings", headers=ah, json={"student_id": c["s1"], "teacher_id": c["asha_t"], "requested_slot": slot})).status_code == 403
    assert (await client.patch(f"{API}/meetings/{mid}", headers=p1, json={"status": "confirmed"})).status_code == 403
    assert (await client.patch(f"{API}/meetings/{mid}", headers=dh, json={"status": "confirmed"})).status_code == 404
    assert (await client.patch(f"{API}/meetings/{mid}", headers=ah, json={"status": "completed"})).status_code == 409
    assert (await client.patch(f"{API}/meetings/{mid}", headers=ah, json={"status": "confirmed"})).json()["status"] == "confirmed"
    today = date.today()
    cal = (await client.get(f"{API}/calendar?from={today}&to={today + timedelta(days=5)}", headers=p1)).json()["items"]
    assert any(i["type"] == "meeting" for i in cal)


async def test_holidays_calendar_and_attendance_link(client, admin):
    c = await build()
    d = date.today() + timedelta(days=10)
    r = await client.post(f"{API}/holidays", headers=admin, json={"name": "Diwali", "start_date": str(d), "end_date": str(d + timedelta(days=2))})
    assert r.status_code == 201 and r.json()["announcement_id"]
    async with SessionLocal() as db:
        n = (await db.execute(select(Notification).where(Notification.type == "announcement"))).scalars().all()
    assert n and not any(x.channel == "sms" for x in n)
    assert (await client.post(f"{API}/holidays", headers=admin, json={"name": "Bad", "start_date": str(d), "end_date": str(d - timedelta(days=1))})).status_code == 422
    ev = await client.post(f"{API}/calendar/events", headers=admin, json={
        "title": "Grade 1 PTM", "start_at": f"{d}T09:00:00+00:00", "audience_type": "grade", "grade_id": c["g1"]})
    assert ev.status_code == 201
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    p2 = await login_headers(client, "p2@school.local", "Parent@123")
    rng = f"from={d - timedelta(days=1)}&to={d + timedelta(days=3)}"
    assert [i["type"] for i in (await client.get(f"{API}/calendar?{rng}", headers=p1)).json()["items"]] == ["holiday", "event"] or \
        {i["type"] for i in (await client.get(f"{API}/calendar?{rng}", headers=p1)).json()["items"]} == {"holiday", "event"}
    assert {i["type"] for i in (await client.get(f"{API}/calendar?{rng}", headers=p2)).json()["items"]} == {"holiday"}
    assert (await client.post(f"{API}/holidays", headers=p1, json={"name": "X", "start_date": str(d), "end_date": str(d)})).status_code == 403
    assert len((await client.get(f"{API}/holidays", headers=p1)).json()["items"]) == 1
