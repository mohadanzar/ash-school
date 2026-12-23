from datetime import date, timedelta

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.communication.models import Notification
from app.modules.administration.models import Grade
from tests.factories import login_headers, make_guardian, make_section, make_staff_user, make_student, make_year

API = "/api/v1"
PERIOD = "2026-06"


async def build():
    async with SessionLocal() as db:
        year = await make_year(db)  # 2026-27, starts June
        sa = await make_section(db, year, "Grade 1", "A")
        s1, e1 = await make_student(db, year, sa, "Ravi")
        s2, e2 = await make_student(db, year, sa, "Sita")
        await make_guardian(db, s1, "p1@school.local", phone="9000000001")
        await make_guardian(db, s2, "p2@school.local", phone="9000000002")
        await make_staff_user(db, "accountant", "acc@school.local")
        await make_staff_user(db, "admin_staff", "office@school.local")
        g1 = (await db.execute(select(Grade).where(Grade.name == "Grade 1"))).scalar_one().id
        await db.commit()
        return dict(sa=str(sa.id), g1=g1, e1=str(e1.id), e2=str(e2.id), s1=str(s1.id), s2=str(s2.id))


async def setup_fees(client, h, c, concession=None):
    cats = {x["name"]: x["id"] for x in (await client.get(f"{API}/fees/categories", headers=h)).json()["items"]}
    tuition = cats.get("Tuition Fee") or (await client.post(f"{API}/fees/categories", headers=h, json={"name": "Tuition Fee"})).json()["id"]
    dep = (await client.post(f"{API}/fees/categories", headers=h, json={"name": "Caution Deposit", "is_refundable": True})).json()["id"]
    r = await client.post(f"{API}/fees/structures", headers=h, json={"grade_id": c["g1"], "items": [
        {"fee_category_id": tuition, "amount": 1000, "frequency": "monthly", "due_day": 10},
        {"fee_category_id": dep, "amount": 500, "frequency": "one_time"}]})
    assert r.status_code == 201, r.text
    a = await client.post(f"{API}/fees/assignments/bulk", headers=h, json={"grade_id": c["g1"]})
    assert a.json() == {"assigned": 2, "already_assigned": 0}, a.text
    return tuition, dep


async def invoices(client, h):
    return (await client.get(f"{API}/fees/invoices", headers=h)).json()["items"]


async def test_setup_assign_concession_and_generate(client):
    c = await build()
    h = await login_headers(client, "acc@school.local", "Staff@1234")
    await setup_fees(client, h, c)
    assert (await client.post(f"{API}/fees/structures", headers=h, json={"grade_id": c["g1"], "items": [{"fee_category_id": 1, "amount": 1}]})).status_code == 409
    con = (await client.post(f"{API}/fees/concessions", headers=h, json={"name": "Sibling 10%", "value": 10})).json()["id"]
    assert (await client.post(f"{API}/fees/assignments", headers=h, json={"enrollment_id": c["e1"], "concession_id": con})).status_code == 422  # reason required
    ok = await client.post(f"{API}/fees/assignments", headers=h, json={"enrollment_id": c["e1"], "concession_id": con, "concession_reason": "Sibling"})
    assert ok.status_code == 201
    g = await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": PERIOD})
    assert g.json() == {"created": 2, "already_existed": 0, "no_fee_assignment": 0, "nothing_due_this_period": 0}, g.text
    again = await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": PERIOD})
    assert again.json()["created"] == 0 and again.json()["already_existed"] == 2
    invs = {i["student"]["name"].split()[0]: i for i in await invoices(client, h)}
    assert invs["Ravi"]["subtotal"] == 1500 and invs["Ravi"]["concession_total"] == 150 and invs["Ravi"]["total_amount"] == 1350
    assert invs["Sita"]["total_amount"] == 1500
    # July: only monthly tuition (deposit is billed in June, the first month of the year)
    await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": "2026-07"})
    july = [i for i in await invoices(client, h) if i["billing_period"] == "2026-07"]
    assert sorted(i["subtotal"] for i in july) == [1000, 1000]
    # office staff cannot manage fees
    oh = await login_headers(client, "office@school.local", "Staff@1234")
    assert (await client.post(f"{API}/fees/categories", headers=oh, json={"name": "X1"})).status_code == 403


async def test_payment_receipt_reverse_and_parent_scope(client):
    c = await build()
    h = await login_headers(client, "acc@school.local", "Staff@1234")
    await setup_fees(client, h, c)
    await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": PERIOD})
    invs = {i["student"]["name"].split()[0]: i for i in await invoices(client, h)}
    iid = invs["Ravi"]["id"]
    pay = lambda **kw: client.post(f"{API}/fees/payments", headers=h, json={"invoice_id": iid, "payment_mode": "cash", **kw})
    assert (await pay(amount=2000)).status_code == 422  # more than balance
    assert (await pay(amount=500, payment_mode="upi")).status_code == 422  # reference required
    assert (await pay(amount=500, payment_date=str(date.today() + timedelta(days=1)))).status_code == 422
    r = await pay(amount=500, idempotency_key="k1")
    assert r.status_code == 201 and r.json()["receipt"]["receipt_number"].startswith("RCP2026-")
    dup = await pay(amount=500, idempotency_key="k1")
    assert dup.json()["id"] == r.json()["id"]
    inv = (await client.get(f"{API}/fees/invoices/{iid}", headers=h)).json()
    assert inv["paid_amount"] == 500 and inv["balance"] == 1000 and inv["status"] in ("partial", "overdue")
    r2 = await pay(amount=1000)
    assert r2.status_code == 201 and (await client.get(f"{API}/fees/invoices/{iid}", headers=h)).json()["status"] == "paid"
    assert (await pay(amount=1)).status_code == 409
    assert r2.json()["receipt"]["receipt_number"] != r.json()["receipt"]["receipt_number"]
    # parent: own invoice and receipt, not the other child's
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    assert [i["student"]["name"] for i in await invoices(client, p1)] == ["Ravi Kumar"]
    assert (await client.get(f"{API}/fees/invoices/{invs['Sita']['id']}", headers=p1)).status_code == 404
    rid = r2.json()["receipt"]["id"]
    assert (await client.get(f"{API}/receipts/{rid}", headers=p1)).status_code == 200
    pdf = await client.get(f"{API}/receipts/{rid}/pdf", headers=p1)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert (await client.post(f"{API}/fees/payments", headers=p1, json={"invoice_id": iid, "amount": 1, "payment_mode": "cash"})).status_code == 403
    assert (await client.get(f"{API}/fees/payments", headers=p1)).status_code == 403
    ledger = (await client.get(f"{API}/students/{c['s1']}/fees", headers=p1)).json()
    assert ledger["total_paid"] == 1500 and ledger["balance"] == 0
    assert (await client.get(f"{API}/students/{c['s2']}/fees", headers=p1)).status_code == 403
    # reverse: needs permission (accountant has it) and reason; receipt voided, invoice reopened
    assert (await client.post(f"{API}/fees/payments/{r2.json()['id']}/reverse", headers=h, json={"reason": "x"})).status_code == 422
    rv = await client.post(f"{API}/fees/payments/{r2.json()['id']}/reverse", headers=h, json={"reason": "Cheque bounced"})
    assert rv.json()["status"] == "reversed"
    assert (await client.get(f"{API}/receipts/{rid}", headers=h)).json()["is_void"] is True
    assert (await client.get(f"{API}/fees/invoices/{iid}", headers=h)).json()["balance"] == 1000
    assert (await client.post(f"{API}/fees/payments/{r2.json()['id']}/reverse", headers=h, json={"reason": "again"})).status_code == 409
    async with SessionLocal() as db:
        n = (await db.execute(select(Notification).where(Notification.type == "payment_received"))).scalars().all()
    assert n and not any(x.channel == "sms" for x in n)


async def test_fine_cancel_refund(client):
    c = await build()
    h = await login_headers(client, "acc@school.local", "Staff@1234")
    await setup_fees(client, h, c)
    await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": PERIOD})
    iid = (await invoices(client, h))[0]["id"]
    f = await client.post(f"{API}/fees/invoices/{iid}/fine", headers=h, json={"amount": 50, "reason": "Late"})
    assert f.json()["total_amount"] in (1550, 1550.0)
    p = (await client.post(f"{API}/fees/payments", headers=h, json={"invoice_id": iid, "amount": 100, "payment_mode": "cash"})).json()
    # refund is only for cancelled invoices or refundable categories: this invoice has a refundable deposit
    assert (await client.post(f"{API}/fees/payments/{p['id']}/refund", headers=h, json={"amount": 500, "reason": "Deposit returned"})).status_code == 422
    assert (await client.post(f"{API}/fees/payments/{p['id']}/refund", headers=h, json={"amount": 40, "reason": "Deposit returned"})).status_code == 201
    assert (await client.post(f"{API}/fees/payments/{p['id']}/reverse", headers=h, json={"reason": "undo"})).status_code == 409  # has refunds
    assert (await client.post(f"{API}/fees/invoices/{iid}/cancel?reason=Left school", headers=h)).json()["status"] == "cancelled"
    assert (await client.post(f"{API}/fees/payments", headers=h, json={"invoice_id": iid, "amount": 10, "payment_mode": "cash"})).status_code == 409
    assert (await client.post(f"{API}/fees/invoices/{iid}/fine", headers=h, json={"amount": 5, "reason": "Late"})).status_code == 409


async def test_pending_reminders_sms_only_here(client):
    c = await build()
    h = await login_headers(client, "acc@school.local", "Staff@1234")
    await setup_fees(client, h, c)
    await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": PERIOD, "due_date": str(date.today() - timedelta(days=5))})
    pend = (await client.get(f"{API}/fees/pending?min_days_overdue=1", headers=h)).json()
    assert pend["total_students"] == 2 and pend["total_due"] == 3000 and pend["items"][0]["guardians"][0]["phone"]
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/fees/pending", headers=p1)).status_code == 403
    assert (await client.post(f"{API}/fees/pending/remind", headers=p1, json={"student_ids": [c["s1"]]})).status_code == 403
    assert (await client.post(f"{API}/fees/pending/remind", headers=h, json={})).status_code == 422
    r = await client.post(f"{API}/fees/pending/remind", headers=h, json={"student_ids": [c["s1"]]})
    assert r.json()["reminders_sent"] == 1
    async with SessionLocal() as db:
        rows = (await db.execute(select(Notification).where(Notification.type == "fee_due"))).scalars().all()
    assert sorted(n.channel for n in rows) == ["email", "in_app", "sms"]
    assert [n.recipient for n in rows if n.channel == "sms"] == ["9000000001"]
    again = await client.post(f"{API}/fees/pending/remind", headers=h, json={"student_ids": [c["s1"]]})
    assert again.json()["reminders_sent"] == 0 and again.json()["skipped_recently_reminded"] == 1
    # daily job: reminds only the one not yet reminded, marks overdue
    from app.modules.finance.jobs import run_daily_finance_jobs
    async with SessionLocal() as db:
        res = await run_daily_finance_jobs(db)
        await db.commit()
    assert res["reminders"]["reminders_sent"] == 1
    # every non-fee notification type never produced an SMS
    async with SessionLocal() as db:
        sms = (await db.execute(select(Notification).where(Notification.channel == "sms"))).scalars().all()
    assert {n.type for n in sms} == {"fee_due"}


async def test_expenses_budget_and_reports(client, admin):
    c = await build()
    h = await login_headers(client, "acc@school.local", "Staff@1234")
    await setup_fees(client, h, c)
    await client.post(f"{API}/fees/invoices/generate", headers=h, json={"grade_id": c["g1"], "billing_period": PERIOD})
    iid = (await invoices(client, h))[0]["id"]
    await client.post(f"{API}/fees/payments", headers=h, json={"invoice_id": iid, "amount": 1000, "payment_mode": "cash"})
    cat = (await client.get(f"{API}/expenses/categories", headers=h)).json()["items"][0]["id"]
    ex = await client.post(f"{API}/expenses", headers=h, json={"category_id": cat, "expense_date": str(date.today()), "amount": 300, "payment_mode": "cash", "description": "Chalk"})
    assert ex.status_code == 201 and ex.json()["status"] == "pending_approval"
    eid = ex.json()["id"]
    assert (await client.post(f"{API}/expenses/{eid}/approve", headers=h)).status_code == 403  # accountant cannot approve
    assert (await client.post(f"{API}/expenses/{eid}/approve", headers=admin)).json()["status"] == "approved"
    assert (await client.patch(f"{API}/expenses/{eid}", headers=h, json={"amount": 1})).status_code == 409
    assert (await client.put(f"{API}/budgets", headers=h, json={"items": [{"category_id": cat, "planned_amount": 1000}]})).status_code == 200
    today = date.today()
    cs = (await client.get(f"{API}/reports/finance/collection-summary?from={today}&to={today}", headers=h)).json()
    assert cs["total"] == 1000 and cs["by_mode"] == {"cash": 1000}
    out = (await client.get(f"{API}/reports/finance/outstanding", headers=h)).json()
    assert out["total"] == 2000
    bva = (await client.get(f"{API}/reports/finance/budget-vs-actual", headers=h)).json()["rows"][0]
    assert bva[1:] == [1000, 300, 700, 30.0]
    db_ = (await client.get(f"{API}/reports/finance/day-book?date={today}", headers=h)).json()
    assert db_["total_in"] == 1000 and db_["total_out"] == 300 and db_["cash_in_hand_movement"] == 700
    gw = (await client.get(f"{API}/reports/finance/grade-wise", headers=h)).json()["rows"]
    assert gw[0][0] == "Grade 1" and gw[0][2] == 1000
    ie = (await client.get(f"{API}/reports/finance/income-expense", headers=h)).json()
    assert ie["total_income"] == 1000 and ie["total_expense"] == 300
    csv_ = await client.get(f"{API}/reports/finance/outstanding?format=csv", headers=h)
    assert csv_.headers["content-type"].startswith("text/csv") and "bucket" in csv_.text
    pdf = await client.get(f"{API}/reports/finance/outstanding?format=pdf", headers=h)
    assert pdf.content.startswith(b"%PDF")
    p1 = await login_headers(client, "p1@school.local", "Parent@123")
    assert (await client.get(f"{API}/reports/finance/outstanding", headers=p1)).status_code == 403
