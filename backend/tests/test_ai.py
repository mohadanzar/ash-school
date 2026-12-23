import random
from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.academics.models import AttendanceRecord
from app.modules.ai import analytics as an
from tests.factories import assign_teacher, login_headers, make_guardian, make_section, make_staff_user, make_student, make_teacher, make_year
from tests.test_exams import build as exam_build, setup_exam
from tests.test_report_cards import published_exam

API = "/api/v1"


def school_days(n):
    out, d = [], date.today() - timedelta(days=1)
    while len(out) < n:
        if d.isoweekday() != 7:
            out.append(d)
        d -= timedelta(days=1)
    return out


async def seed_attendance(enrs, patterns):
    """patterns: list of callables(i)->status, one per enrollment."""
    async with SessionLocal() as db:
        from app.modules.administration.models import User
        uid = (await db.execute(select(User.id).limit(1))).scalar_one()
        for e, pat in zip(enrs, patterns):
            for i, d in enumerate(school_days(40)):
                db.add(AttendanceRecord(enrollment_id=e, attendance_date=d, status=pat(i), marked_by=uid))
        await db.commit()


async def test_attendance_prediction_flow_and_scope(client, admin):
    c = await exam_build()
    import uuid
    enr = [uuid.UUID(x) for x in c["enr"]]
    await seed_attendance(enr, [lambda i: "absent" if i < 6 or i % 3 == 0 else "present", lambda i: "present", lambda i: "late" if i % 5 == 0 else "present"])
    r = await client.post(f"{API}/ai/attendance/predictions/run", headers=admin)
    assert r.status_code == 200 and r.json()["predicted"] == 3 and r.json()["model"] == "heuristic-v1"
    items = (await client.get(f"{API}/ai/attendance/predictions", headers=admin)).json()["items"]
    assert items[0]["student"].startswith("Ravi") and items[0]["risk_level"] == "high" and items[0]["factors"]
    assert items[-1]["risk_level"] == "low"
    assert (await client.get(f"{API}/ai/attendance/predictions?risk_level=high", headers=admin)).json()["items"].__len__() == 1
    ah = await login_headers(client, c["asha"], "Teach@1234")
    assert (await client.get(f"{API}/ai/attendance/predictions", headers=ah)).status_code == 200
    assert (await client.post(f"{API}/ai/attendance/predictions/run", headers=ah)).status_code == 403
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/ai/attendance/predictions", headers=p1)).status_code == 403
    assert (await client.get(f"{API}/ai/students/{c['stud'][0]}/attendance-prediction", headers=p1)).status_code == 403
    one = await client.get(f"{API}/ai/students/{c['stud'][0]}/attendance-prediction", headers=ah)
    assert one.json()["risk_level"] == "high"
    # stored insights from the run
    g = await client.post(f"{API}/ai/insights/generate", headers=admin)
    assert g.json()["created"] >= 1
    assert (await client.post(f"{API}/ai/insights/generate", headers=admin)).json()["created"] == 0  # no duplicates
    ins = (await client.get(f"{API}/ai/insights?type=attendance_risk", headers=admin)).json()["items"]
    assert ins and ins[0]["severity"] == "alert"
    assert (await client.patch(f"{API}/ai/insights/{ins[0]['id']}", headers=ah, json={"status": "reviewed"})).status_code == 403
    assert (await client.patch(f"{API}/ai/insights/{ins[0]['id']}", headers=admin, json={"status": "reviewed"})).json()["status"] == "reviewed"
    assert (await client.get(f"{API}/ai/insights", headers=p1)).status_code == 403
    assert (await client.get(f"{API}/ai/insights/{ins[0]['id']}", headers=ah)).status_code == 200


def test_logistic_model_path_trains_and_scores():
    rng = random.Random(1)
    start = date.today() - timedelta(days=200)
    history = {}
    for k in range(40):
        flaky = k % 2 == 0
        recs = []
        for i in range(160):
            d = start + timedelta(days=i)
            if d.isoweekday() == 7:
                continue
            p_abs = 0.35 if flaky else 0.03
            recs.append((d, "absent" if rng.random() < p_abs else "present"))
        history[k] = recs
    X, y = an.build_training_set(history, end_of := start + timedelta(days=160))
    trained = an.train_model(X, y)
    assert trained is not None and trained[2]["auc_holdout"] > 0.6
    model, stats, _ = trained
    end = start + timedelta(days=160)
    bad = an.features_at(history[0], end)
    good = an.features_at(history[1], end)
    assert an.model_score(model, stats, bad)[0] > an.model_score(model, stats, good)[0]
    assert an.train_model(X[:50], y[:50]) is None  # too little data -> heuristic fallback


async def test_performance_and_analysis(client, admin):
    c = await exam_build()
    await published_exam(client, admin, c)
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    ah = await login_headers(client, c["asha"], "Teach@1234")
    perf = (await client.get(f"{API}/ai/students/{c['stud'][0]}/performance", headers=p1)).json()
    assert perf["overall_average"] == round(130 * 100 / 150, 1)
    assert "Ravi" in perf["narrative"] and {s["subject"] for s in perf["subjects"]} == {"Maths", "English"}
    assert (await client.get(f"{API}/ai/students/{c['stud'][1]}/performance", headers=p1)).status_code == 403
    exams = (await client.get(f"{API}/exams", headers=admin)).json()["items"]
    a = (await client.get(f"{API}/ai/academics/analysis?exam_id={exams[0]['id']}", headers=ah)).json()
    assert a["subjects"][0]["subject"] in ("English", "Maths") and a["narrative"]
    assert (await client.get(f"{API}/ai/academics/analysis?exam_id={exams[0]['id']}", headers=p1)).status_code == 403


async def test_finance_insights(client):
    from tests.test_finance import build as fbuild, setup_fees, PERIOD
    c = await fbuild()
    h = await login_headers(client, "acc@school.local", "Staff@1234")
    await setup_fees(client, h, c)
    await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": PERIOD, "due_date": str(date.today() - timedelta(days=70))})
    f = (await client.get(f"{API}/ai/finance/insights", headers=h)).json()
    assert f["ageing"]["60+"] == 3000 and len(f["students_at_overdue_risk"]) == 2 and "60 days" in f["narrative"]
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/ai/finance/insights", headers=p1)).status_code == 403


async def test_assistant_offline_respects_identity(client, admin):
    c = await exam_build()
    import uuid
    await seed_attendance([uuid.UUID(x) for x in c["enr"]], [lambda i: "absent" if i % 2 else "present", lambda i: "present", lambda i: "present"])
    ah = await login_headers(client, c["asha"], "Teach@1234")
    r = await client.post(f"{API}/ai/assistant/chat", headers=ah, json={"message": "Which students in Grade 1 have attendance below 75%?"})
    assert r.status_code == 200 and "Ravi Kumar" in r.json()["reply"] and "Sita" not in r.json()["reply"]
    assert r.json()["sources"][0]["tool"] == "attendance_below"
    cid = r.json()["conversation_id"]
    more = await client.post(f"{API}/ai/assistant/chat", headers=ah, json={"conversation_id": cid, "message": "How many students are there?"})
    assert more.json()["conversation_id"] == cid
    hist = (await client.get(f"{API}/ai/assistant/conversations/{cid}", headers=ah)).json()["messages"]
    assert [m["role"] for m in hist] == ["user", "assistant", "user", "assistant"]
    # parent: own child fine, class list refused, another family's child not found, others' conversations hidden
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    own = await client.post(f"{API}/ai/assistant/chat", headers=p1, json={"message": "What is Ravi's attendance?"})
    assert "Ravi" in own.json()["reply"] and "%" in own.json()["reply"]
    lst = await client.post(f"{API}/ai/assistant/chat", headers=p1, json={"message": "Which students have attendance below 75%?"})
    assert lst.json()["sources"][0]["refused"] is True and "Kumar" not in lst.json()["reply"]
    other = await client.post(f"{API}/ai/assistant/chat", headers=p1, json={"message": "What is Sita's attendance?"})
    assert "could not find" in other.json()["reply"] and "%" not in other.json()["reply"]
    assert (await client.get(f"{API}/ai/assistant/conversations/{cid}", headers=p1)).status_code == 404
    assert (await client.delete(f"{API}/ai/assistant/conversations/{cid}", headers=p1)).status_code == 404
    fees = await client.post(f"{API}/ai/assistant/chat", headers=ah, json={"message": "Show pending fees"})
    assert fees.json()["sources"][0]["refused"] is True
    sse = await client.post(f"{API}/ai/assistant/chat", headers=ah, json={"message": "hello there", "stream": True})
    assert sse.headers["content-type"].startswith("text/event-stream") and "event: done" in sse.text
    assert (await client.delete(f"{API}/ai/assistant/conversations/{cid}", headers=ah)).status_code == 204


async def test_assistant_llm_loop_uses_callers_scope(client, monkeypatch):
    c = await exam_build()
    import uuid
    await seed_attendance([uuid.UUID(x) for x in c["enr"]], [lambda i: "present"] * 3)
    from app.modules.ai import assistant

    class FakeMessages:
        def __init__(self):
            self.calls = 0

        async def create(self, **kw):
            self.calls += 1
            if self.calls == 1:
                block = SimpleNamespace(type="tool_use", id="t1", name="school_strength", input={}, model_dump=lambda: {"type": "tool_use", "id": "t1", "name": "school_strength", "input": {}})
                return SimpleNamespace(content=[block])
            result = kw["messages"][-1]["content"][0]["content"]
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="LLM saw: " + result[:200])])

    fake = SimpleNamespace(messages=FakeMessages())
    monkeypatch.setattr(assistant, "make_client", lambda: fake)
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    r = await client.post(f"{API}/ai/assistant/chat", headers=p1, json={"message": "anything"})
    assert r.status_code == 200 and "only available to staff" in r.json()["reply"]  # tool refused for a parent
    assert r.json()["sources"][0]["refused"] is True
    ah = await login_headers(client, c["asha"], "Teach@1234")
    fake.messages.calls = 0
    ok = await client.post(f"{API}/ai/assistant/chat", headers=ah, json={"message": "anything"})
    assert "There are 3 active students" in ok.json()["reply"]
