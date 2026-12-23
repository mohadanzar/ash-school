from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.communication.models import Notification
from tests.test_exams import API, build, login_headers, setup_exam


async def published_exam(client, admin, c):
    eid, subs = await setup_exam(client, admin, c)
    ah = await login_headers(client, c["asha"], "Teach@1234")
    bh = await login_headers(client, c["ben"], "Teach@1234")
    await client.post(f"{API}/exams/{eid}/open-marks-entry", headers=admin)
    rows = lambda a, b, cc: {"items": [{"enrollment_id": c["enr"][0], "marks_obtained": a},
                                       {"enrollment_id": c["enr"][1], "marks_obtained": b},
                                       {"enrollment_id": c["enr"][2], "marks_obtained": cc}]}
    await client.put(f"{API}/exams/{eid}/subjects/{subs['Maths']}/marks", headers=ah, json=rows(90, 70, 50))
    await client.put(f"{API}/exams/{eid}/subjects/{subs['English']}/marks", headers=bh, json=rows(40, 30, 20))
    assert (await client.post(f"{API}/exams/{eid}/publish", headers=admin)).status_code == 200
    return ah


async def test_report_card_lifecycle(client, admin):
    c = await build()
    ah = await published_exam(client, admin, c)
    bh = await login_headers(client, c["ben"], "Teach@1234")
    body = {"section_id": c["sa"], "term_name": "Term 1"}
    assert (await client.post(f"{API}/report-cards/generate", headers=bh, json=body)).status_code == 403
    r = await client.post(f"{API}/report-cards/generate", headers=ah, json=body)
    assert r.status_code == 200 and r.json()["generated"] == 3, r.text
    cards = (await client.get(f"{API}/report-cards?section_id={c['sa']}&term_name=Term 1", headers=ah)).json()["items"]
    assert [x["rank_in_section"] for x in cards] == [1, 2, 3]
    assert float(cards[0]["percentage"]) == round(130 * 100 / 150, 2)
    cid = cards[0]["id"]
    d = (await client.get(f"{API}/report-cards/{cid}", headers=ah)).json()
    assert len(d["subjects"]) == 2 and d["student"]["name"].startswith("Ravi")
    # approve requires coordinator remarks; coordinator cannot approve
    assert (await client.post(f"{API}/report-cards/{cid}/approve", headers=admin)).status_code == 422
    assert (await client.patch(f"{API}/report-cards/{cid}", headers=ah, json={"principal_remarks": "x"})).status_code == 403
    assert (await client.patch(f"{API}/report-cards/{cid}", headers=ah, json={"coordinator_remarks": "Excellent"})).status_code == 200
    assert (await client.put(f"{API}/report-cards/{cid}/co-scholastic", headers=ah,
                             json={"items": [{"area": "art", "grade_code": "A"}]})).status_code == 200
    assert (await client.put(f"{API}/report-cards/{cid}/co-scholastic", headers=ah,
                             json={"items": [{"area": "dance"}]})).status_code == 422
    assert (await client.post(f"{API}/report-cards/{cid}/approve", headers=admin)).status_code == 200
    # parent sees nothing until published
    ph = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/report-cards", headers=ph)).json()["total"] == 0
    assert (await client.get(f"{API}/report-cards/{cid}", headers=ph)).status_code == 404
    pub = await client.post(f"{API}/report-cards/publish", headers=admin, json=body)
    assert pub.json() == {"published": 1, "still_draft": 2}
    assert (await client.get(f"{API}/report-cards/{cid}", headers=ph)).status_code == 200
    assert (await client.get(f"{API}/report-cards", headers=ph)).json()["total"] == 1
    p2 = await login_headers(client, "p2@school.local", "Parent@123")
    assert (await client.get(f"{API}/report-cards/{cid}", headers=p2)).status_code == 404
    pdf = await client.get(f"{API}/report-cards/{cid}/pdf", headers=ph)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert (await client.patch(f"{API}/report-cards/{cid}", headers=ah, json={"coordinator_remarks": "y"})).status_code == 409
    assert (await client.post(f"{API}/report-cards/generate", headers=ah, json=body)).status_code == 409
    async with SessionLocal() as db:
        n = (await db.execute(select(Notification).where(Notification.type == "report_card"))).scalars().all()
    assert n and not any(x.channel == "sms" for x in n)


async def test_generate_needs_published_exam(client, admin):
    c = await build()
    ah = await login_headers(client, c["asha"], "Teach@1234")
    r = await client.post(f"{API}/report-cards/generate", headers=ah, json={"section_id": c["sa"], "term_name": "Term 1"})
    assert r.status_code == 422
