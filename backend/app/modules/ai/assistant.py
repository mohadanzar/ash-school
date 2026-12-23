"""AI assistant. Tools run with the caller's identity; the LLM (if configured) only chooses tools and words answers.

Without an API key the assistant uses a rule-based router over the same tools, so it works fully offline.
"""
import json
import re
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import NotFound
from app.core.permissions import CurrentUser, require_permission, teacher_section_ids, visible_student_ids
from app.modules.ai import analytics as an
from app.modules.ai.models import AiConversation, AiMessage
from app.modules.academics.models import AttendanceRecord
from app.modules.administration.models import Grade, Section
from app.modules.communication.models import CalendarEvent, Holiday
from app.modules.finance.common import balance
from app.modules.finance.models import FeeInvoice
from app.modules.students.models import Enrollment, Student

router = APIRouter(tags=["ai-assistant"])

SYSTEM = (
    "You are the assistant of a primary school (LKG to Grade 5) management system. Answer only from the results of the "
    "tools you call; never invent figures or names. If a tool says you are not allowed to see something, say so politely. "
    "Be brief and plain. Money is in rupees."
)


class ToolError(Exception):
    pass


# ------------------------------------------------------------------ tools (each returns {"data":..., "text":...})


async def _scoped_students(db: AsyncSession, cu: CurrentUser) -> list[tuple[uuid.UUID, str, str, uuid.UUID, str, str]]:
    ids = await visible_student_ids(db, cu)
    q = (select(Student.id, Student.first_name, Student.last_name, Section.id, Section.name, Grade.name)
         .join(Enrollment, Enrollment.student_id == Student.id).join(Section, Section.id == Enrollment.section_id)
         .join(Grade, Grade.id == Section.grade_id).where(Enrollment.status == "active").limit(3000))
    if ids is not None:
        q = q.where(Student.id.in_(ids))
    return list((await db.execute(q)).all())


async def _find_student(db: AsyncSession, cu: CurrentUser, name: str | None):
    people = await _scoped_students(db, cu)
    if not name:
        if cu.is_parent and len(people) == 1:
            return people[0]
        if cu.is_parent and people:
            raise ToolError("Which child do you mean? " + ", ".join(p[1] for p in people))
        raise ToolError("Which student do you mean?")
    n = name.strip().lower()
    hits = [p for p in people if n == f"{p[1]} {p[2]}".lower() or n == p[1].lower() or n in f"{p[1]} {p[2]}".lower()]
    if not hits:
        raise ToolError(f"I could not find a student called '{name}' that you can access.")
    if len(hits) > 1:
        raise ToolError("More than one student matches: " + ", ".join(f"{p[1]} {p[2]} ({p[5]} {p[4]})" for p in hits[:6]))
    return hits[0]


def _grade_filter(people, grade: str | None, section: str | None):
    out = people
    if grade:
        out = [p for p in out if p[5].lower() == grade.lower()]
    if section:
        out = [p for p in out if p[4].lower() == section.lower()]
    return out


async def tool_attendance_below(db, cu, threshold: float = 75, grade: str | None = None, section: str | None = None, days: int = 30):
    if cu.is_parent:
        raise ToolError("Class attendance lists are only available to school staff.")
    people = _grade_filter(await _scoped_students(db, cu), grade, section)
    since = date.today() - timedelta(days=days)
    rows = (await db.execute(select(Enrollment.student_id, AttendanceRecord.status, func.count())
                             .join(AttendanceRecord, AttendanceRecord.enrollment_id == Enrollment.id)
                             .where(AttendanceRecord.attendance_date >= since, Enrollment.student_id.in_([p[0] for p in people]))
                             .group_by(Enrollment.student_id, AttendanceRecord.status))).all()
    agg: dict = {}
    for sid, st, n in rows:
        a = agg.setdefault(sid, [0.0, 0])
        a[0] += an.ATTENDED.get(st, 0) * n
        a[1] += n
    low = []
    for sid, fn, ln, _, sec, gr in people:
        if sid in agg and agg[sid][1] and agg[sid][0] * 100 / agg[sid][1] < threshold:
            low.append({"student": f"{fn} {ln}", "class": f"{gr} {sec}", "attendance": an.pct(*agg[sid]), "days_marked": agg[sid][1]})
    low.sort(key=lambda r: r["attendance"])
    scope = " ".join(x for x in (grade, section) if x) or "your classes"
    text = (f"{len(low)} student(s) in {scope} have attendance below {threshold:g}% over the last {days} days."
            + "".join(f"\n- {r['student']} ({r['class']}): {r['attendance']}%" for r in low[:15]))
    return {"data": low, "text": text}


async def tool_student_attendance(db, cu, student: str | None = None):
    sid, fn, ln, *_ = await _find_student(db, cu, student)
    rate = await an.attendance_rate(db, sid)
    recent = await an.attendance_rate(db, sid, date.today() - timedelta(days=30))
    if rate is None:
        return {"data": {}, "text": f"No attendance has been recorded for {fn} yet."}
    return {"data": {"overall": rate, "last_30_days": recent}, "text": f"{fn} {ln}'s attendance is {rate}% overall and {recent}% over the last 30 days."}


async def tool_student_performance(db, cu, student: str | None = None):
    sid, *_ = await _find_student(db, cu, student)
    p = await an.student_performance(db, sid)
    return {"data": {k: p[k] for k in ("overall_average", "direction", "strengths", "weak_subjects", "attendance_percentage")}, "text": p["narrative"]}


async def tool_fee_balance(db, cu, student: str | None = None):
    if not (cu.has_admin_scope or cu.is_parent) or not (cu.can("fees:read")):
        raise ToolError("Fee information is only available to parents (for their own children) and the accounts office.")
    sid, fn, ln, *_ = await _find_student(db, cu, student)
    invs = (await db.execute(select(FeeInvoice).where(FeeInvoice.enrollment_id.in_(select(Enrollment.id).where(Enrollment.student_id == sid)),
                                                      FeeInvoice.status != "cancelled"))).scalars().all()
    due = round(sum(balance(i) for i in invs), 2)
    over = [i for i in invs if i.status == "overdue"]
    text = f"{fn} {ln} has Rs {due:,.2f} outstanding" + (f", of which {len(over)} invoice(s) are overdue." if over else ".") if due else f"{fn} {ln} has no fees outstanding."
    return {"data": {"outstanding": due, "overdue_invoices": len(over)}, "text": text}


async def tool_pending_fees(db, cu, grade: str | None = None):
    if not (cu.has_admin_scope and cu.can("fees:read")):
        raise ToolError("The school-wide pending fee list is only available to the accounts office and the principal.")
    q = select(FeeInvoice, Grade.name).join(Enrollment, Enrollment.id == FeeInvoice.enrollment_id).join(
        Section, Section.id == Enrollment.section_id).join(Grade, Grade.id == Section.grade_id).where(
        FeeInvoice.status.in_(["pending", "partial", "overdue"]), FeeInvoice.due_date < date.today())
    rows = [(i, g) for i, g in (await db.execute(q)).all() if balance(i) > 0 and (not grade or g.lower() == grade.lower())]
    total = round(sum(balance(i) for i, _ in rows), 2)
    by_grade: dict = {}
    for i, g in rows:
        by_grade[g] = round(by_grade.get(g, 0) + balance(i), 2)
    text = f"Overdue fees total Rs {total:,.2f} across {len(rows)} invoice(s)." + "".join(f"\n- {g}: Rs {v:,.2f}" for g, v in sorted(by_grade.items()))
    return {"data": {"total": total, "by_grade": by_grade}, "text": text}


async def tool_school_strength(db, cu):
    if cu.is_parent:
        raise ToolError("School strength figures are only available to staff.")
    secs = None if cu.has_admin_scope else await teacher_section_ids(db, cu)
    q = (select(Grade.name, Section.name, func.count(Enrollment.id)).join(Section, Section.grade_id == Grade.id)
         .join(Enrollment, (Enrollment.section_id == Section.id) & (Enrollment.status == "active")).group_by(Grade.name, Section.name, Grade.id).order_by(Grade.id, Section.name))
    if secs is not None:
        q = q.where(Section.id.in_(secs))
    rows = (await db.execute(q)).all()
    total = sum(n for _, _, n in rows)
    return {"data": [{"class": f"{g} {s}", "students": n} for g, s, n in rows],
            "text": f"There are {total} active students." + "".join(f"\n- {g} {s}: {n}" for g, s, n in rows)}


async def tool_upcoming_events(db, cu, days: int = 14):
    today, end = date.today(), date.today() + timedelta(days=days)
    hol = (await db.execute(select(Holiday).where(Holiday.end_date >= today, Holiday.start_date <= end).order_by(Holiday.start_date))).scalars().all()
    ev = (await db.execute(select(CalendarEvent).where(CalendarEvent.start_at >= func.now(), CalendarEvent.start_at <= func.now() + timedelta(days=days),
                                                       CalendarEvent.audience_type.in_(["all", "parents", "staff"])).order_by(CalendarEvent.start_at))).scalars().all()
    items = [{"type": "holiday", "title": h.name, "date": str(h.start_date)} for h in hol] + [{"type": "event", "title": e.title, "date": str(e.start_at.date())} for e in ev]
    text = f"{len(items)} upcoming item(s) in the next {days} days." + "".join(f"\n- {i['date']}: {i['title']}" for i in items)
    return {"data": items, "text": text}


TOOLS = {
    "attendance_below": (tool_attendance_below, "Students whose attendance is below a percentage, optionally for one grade/section.",
                         {"threshold": {"type": "number"}, "grade": {"type": "string", "description": "e.g. 'Grade 3', 'LKG'"}, "section": {"type": "string"}, "days": {"type": "integer"}}),
    "student_attendance": (tool_student_attendance, "Attendance percentage for one student.", {"student": {"type": "string"}}),
    "student_performance": (tool_student_performance, "Exam performance summary for one student.", {"student": {"type": "string"}}),
    "fee_balance": (tool_fee_balance, "Outstanding fees for one student.", {"student": {"type": "string"}}),
    "pending_fees": (tool_pending_fees, "School-wide overdue fees (accounts office only).", {"grade": {"type": "string"}}),
    "school_strength": (tool_school_strength, "Number of students per class.", {}),
    "upcoming_events": (tool_upcoming_events, "Upcoming holidays and events.", {"days": {"type": "integer"}}),
}


async def run_tool(db, cu, name: str, args: dict) -> dict:
    if name not in TOOLS:
        return {"data": None, "text": f"Unknown tool {name}"}
    fn = TOOLS[name][0]
    allowed = set(TOOLS[name][2])
    try:
        return await fn(db, cu, **{k: v for k, v in (args or {}).items() if k in allowed and v is not None})
    except ToolError as e:
        return {"data": None, "text": str(e), "refused": True}


# ------------------------------------------------------------------ rule-based router (offline)


GRADE_RE = re.compile(r"\b(lkg|ukg|grade\s*[1-5])\b", re.I)


def _grade_from(text: str) -> str | None:
    m = GRADE_RE.search(text)
    if not m:
        return None
    g = m.group(1).lower().replace(" ", "")
    return g.upper() if g in ("lkg", "ukg") else f"Grade {g[-1]}"


async def route(db, cu, text: str) -> tuple[str, dict]:
    t = text.lower()
    people = await _scoped_students(db, cu)
    named = next((p for p in sorted(people, key=lambda p: -len(p[1])) if re.search(rf"\b{re.escape(p[1].lower())}\b", t)), None)
    student = f"{named[1]} {named[2]}" if named else None
    if student is None:
        # a name was mentioned that is not one of the caller's visible students: ask the tool, which will say "not found"
        m = re.search(r"(?:\b(?:of|for|about|is|does|doing)\s+|^|\s)([A-Z][a-z]{2,})'s\b|\b(?:of|for|about|is|does|doing)\s+([A-Z][a-z]{2,})\b", text)
        cand = (m.group(1) or m.group(2)) if m else None
        if cand and cand.lower() not in {"grade", "school", "the", "all", "your"} and not GRADE_RE.search(cand):
            student = cand
    num = re.search(r"(\d{1,3})\s*%|below\s*(\d{1,3})|less than\s*(\d{1,3})", t)
    threshold = float(next(g for g in num.groups() if g)) if num else 75
    if "attendance" in t or "absent" in t:
        if student or (cu.is_parent and "below" not in t):
            return "student_attendance", {"student": student}
        return "attendance_below", {"threshold": threshold, "grade": _grade_from(text)}
    if any(w in t for w in ("fee", "due", "pending", "balance", "outstanding", "owe")):
        if student or cu.is_parent:
            return "fee_balance", {"student": student}
        return "pending_fees", {"grade": _grade_from(text)}
    if any(w in t for w in ("performance", "marks", "result", "doing", "grade point", "score", "progress")):
        return "student_performance", {"student": student}
    if any(w in t for w in ("strength", "how many students", "number of students", "enrolment", "enrollment")):
        return "school_strength", {}
    if any(w in t for w in ("event", "holiday", "upcoming", "calendar", "sports day")):
        return "upcoming_events", {}
    return "", {}


HELP = ("I can help with: attendance (e.g. \"Which students in Grade 3 have attendance below 75%?\"), a student's "
        "performance or fees, class strength, and upcoming events. Try asking one of those.")


async def answer_offline(db, cu, text: str) -> tuple[str, list[dict]]:
    name, args = await route(db, cu, text)
    if not name:
        return HELP, []
    res = await run_tool(db, cu, name, args)
    return res["text"], [{"tool": name, "args": args, "refused": bool(res.get("refused"))}]


# ------------------------------------------------------------------ LLM loop (when an API key is set)


def make_client():
    if not settings.anthropic_api_key:
        return None
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        return None
    return anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)


def tool_schemas() -> list[dict]:
    return [{"name": n, "description": desc, "input_schema": {"type": "object", "properties": props}} for n, (_, desc, props) in TOOLS.items()]


async def answer_llm(client, db, cu, history: list[dict], text: str) -> tuple[str, list[dict]]:
    messages = history + [{"role": "user", "content": text}]
    sources: list[dict] = []
    for _ in range(5):
        resp = await client.messages.create(model=settings.anthropic_model, max_tokens=1024, system=SYSTEM,
                                            tools=tool_schemas(), messages=messages)
        uses = [b for b in resp.content if getattr(b, "type", "") == "tool_use"]
        if not uses:
            return "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text").strip(), sources
        messages.append({"role": "assistant", "content": [b.model_dump() if hasattr(b, "model_dump") else b for b in resp.content]})
        results = []
        for u in uses:
            res = await run_tool(db, cu, u.name, dict(u.input))
            sources.append({"tool": u.name, "args": dict(u.input), "refused": bool(res.get("refused"))})
            results.append({"type": "tool_result", "tool_use_id": u.id, "content": json.dumps({"text": res["text"], "data": res["data"]}, default=str)[:6000]})
        messages.append({"role": "user", "content": results})
    return "I could not complete that request. Please try asking in a simpler way.", sources


# ------------------------------------------------------------------ endpoints


class ChatIn(BaseModel):
    conversation_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=2000)
    stream: bool = False


async def _conversation(db: AsyncSession, cu: CurrentUser, cid: uuid.UUID) -> AiConversation:
    c = await db.get(AiConversation, cid)
    if c is None or c.user_id != cu.id:
        raise NotFound("Conversation not found")
    return c


@router.post("/ai/assistant/chat")
async def chat(body: ChatIn, cu: CurrentUser = Depends(require_permission("ai:chat")), db: AsyncSession = Depends(get_db)):
    conv = await _conversation(db, cu, body.conversation_id) if body.conversation_id else None
    if conv is None:
        conv = AiConversation(user_id=cu.id, title=body.message[:80])
        db.add(conv)
        await db.flush()
    prior = (await db.execute(select(AiMessage).where(AiMessage.conversation_id == conv.id, AiMessage.role.in_(["user", "assistant"]))
                              .order_by(AiMessage.created_at))).scalars().all()
    history = [{"role": m.role, "content": m.content} for m in prior][-12:]
    db.add(AiMessage(conversation_id=conv.id, role="user", content=body.message))
    client = make_client()
    if client is not None:
        try:
            reply, sources = await answer_llm(client, db, cu, history, body.message)
        except Exception:  # noqa: BLE001 - fall back to the offline router if the LLM is unreachable
            reply, sources = await answer_offline(db, cu, body.message)
    else:
        reply, sources = await answer_offline(db, cu, body.message)
    for s in sources:
        db.add(AiMessage(conversation_id=conv.id, role="tool", content="", tool_name=s["tool"], tool_args=s["args"]))
    db.add(AiMessage(conversation_id=conv.id, role="assistant", content=reply, sources=sources))
    await db.flush()
    if not body.stream:
        return {"conversation_id": conv.id, "reply": reply, "sources": sources}

    async def events():
        yield f"event: meta\ndata: {json.dumps({'conversation_id': str(conv.id), 'sources': sources})}\n\n"
        for i in range(0, len(reply), 40):
            yield f"event: token\ndata: {json.dumps(reply[i:i + 40])}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/ai/assistant/conversations")
async def conversations(cu: CurrentUser = Depends(require_permission("ai:chat")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AiConversation).where(AiConversation.user_id == cu.id).order_by(AiConversation.created_at.desc()).limit(100))).scalars()
    return {"items": [{"id": c.id, "title": c.title, "created_at": c.created_at} for c in rows]}


@router.get("/ai/assistant/conversations/{cid}")
async def conversation(cid: uuid.UUID, cu: CurrentUser = Depends(require_permission("ai:chat")), db: AsyncSession = Depends(get_db)):
    c = await _conversation(db, cu, cid)
    msgs = (await db.execute(select(AiMessage).where(AiMessage.conversation_id == c.id, AiMessage.role != "tool").order_by(AiMessage.created_at))).scalars()
    return {"id": c.id, "title": c.title, "messages": [{"role": m.role, "content": m.content, "sources": m.sources, "created_at": m.created_at} for m in msgs]}


@router.delete("/ai/assistant/conversations/{cid}", status_code=204)
async def delete_conversation(cid: uuid.UUID, cu: CurrentUser = Depends(require_permission("ai:chat")), db: AsyncSession = Depends(get_db)):
    await db.delete(await _conversation(db, cu, cid))
