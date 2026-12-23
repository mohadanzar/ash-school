import { useMemo, useState } from "react";
import { useQueries, useQueryClient } from "@tanstack/react-query";
import { Plus, Send } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, Loading, Modal, SelectInput, Tabs, TextArea, TextInput, useAction, useGet } from "@/components/kit";
import { fmtDateTime, toIso, toLocalInput } from "./lib";

interface Child { student_id: string; name: string; class: string | null }
interface Opt { value: string; label: string }
interface Thread { id: string; student_id: string; student: string; subject: string | null; status: string; last_message: string | null; last_at: string | null; unread: number }
interface ThreadDetail { id: string; subject: string | null; status: string; messages: { id: string; mine: boolean; body: string; attachment_url: string | null; sent_at: string; read_at: string | null }[] }
interface Meeting { id: string; student_id: string; teacher_id: string; requested_slot: string; confirmed_slot: string | null; mode: string; purpose: string | null; status: string; notes: string | null }
interface TimetableGrid { days: { periods: { entry: { teacher_id: string; teacher: string } | null }[] }[] }
interface ClassRow { section_id: string; section: string; grade: string }
interface SectionStudents { items: { student_id: string; name: string }[] }

/** Who the current user can message: students (teachers) or children + their teachers (parents). */
function useDirectory() {
  const { persona, me } = useAuth();
  const parent = persona === "parent";
  const children = ((me?.children as Child[] | undefined) ?? []);
  const classes = useGet<{ items: ClassRow[] }>(["my-classes"], "/teachers/me/classes", {}, !parent);
  const sectionIds = useMemo(() => [...new Set((classes.data?.items ?? []).map((c) => c.section_id))], [classes.data]);
  const studentQs = useQueries({ queries: sectionIds.map((id) => ({ queryKey: ["section-students", id], queryFn: async () => (await api.get<SectionStudents>(`/sections/${id}/students`)).data })) });
  const profileQs = useQueries({ queries: parent ? children.map((c) => ({ queryKey: ["student-section", c.student_id], queryFn: async () => (await api.get<{ current_enrollment: { section_id: string } | null }>(`/students/${c.student_id}`)).data })) : [] });
  const ttQs = useQueries({ queries: parent ? profileQs.map((p, i) => ({
    queryKey: ["child-timetable", children[i]?.student_id, p.data?.current_enrollment?.section_id], enabled: !!p.data?.current_enrollment,
    queryFn: async () => (await api.get<TimetableGrid>(`/timetable/sections/${p.data!.current_enrollment!.section_id}`)).data,
  })) : [] });

  const students: Opt[] = parent ? children.map((c) => ({ value: c.student_id, label: c.class ? `${c.name} (${c.class})` : c.name }))
    : [...new Map(studentQs.flatMap((q) => q.data?.items ?? []).map((s) => [s.student_id, { value: s.student_id, label: s.name }])).values()];
  const teachersByChild: Record<string, Opt[]> = {};
  const teacherNames: Record<string, string> = {};
  if (parent) children.forEach((c, i) => {
    const m = new Map<string, string>();
    ttQs[i]?.data?.days.forEach((d) => d.periods.forEach((p) => { if (p.entry) m.set(p.entry.teacher_id, p.entry.teacher); }));
    teachersByChild[c.student_id] = [...m].map(([value, label]) => ({ value, label }));
    m.forEach((l, id) => { teacherNames[id] = l; });
  });
  return { parent, students, teachersByChild, teacherNames, studentNames: Object.fromEntries(students.map((s) => [s.value, s.label])) as Record<string, string> };
}

export default function Messages() {
  const [tab, setTab] = useState("threads");
  const dir = useDirectory();
  return (
    <>
      <PageHeader title="Messages" subtitle={dir.parent ? "Talk to your child's teachers and request meetings" : "Conversations with parents and meeting requests"} />
      <Tabs tabs={[{ id: "threads", label: "Conversations" }, { id: "meetings", label: "Meetings" }]} value={tab} onChange={setTab} />
      {tab === "threads" ? <Threads dir={dir} /> : <Meetings dir={dir} />}
    </>
  );
}

type Dir = ReturnType<typeof useDirectory>;

function Threads({ dir }: { dir: Dir }) {
  const qc = useQueryClient();
  const q = useGet<{ items: Thread[] }>(["threads"], "/messages/threads");
  const [sel, setSel] = useState<string | null>(null);
  const [newOpen, setNewOpen] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["threads"] });
  return (
    <div className="grid gap-4 md:grid-cols-[320px_1fr]">
      <div className="card !p-0">
        <div className="flex items-center justify-between border-b border-black/5 px-4 py-3">
          <span className="text-sm font-semibold">Conversations</span>
          <button className="btn-primary !py-1" onClick={() => setNewOpen(true)}><Plus className="mr-1 h-4 w-4" />New</button>
        </div>
        <Loading q={q}>{(d) => d.items.length === 0 ? <p className="p-4 text-sm text-ink-faint">No conversations yet.</p> : (
          <ul className="max-h-[60vh] divide-y divide-black/5 overflow-y-auto">
            {d.items.map((t) => (
              <li key={t.id}>
                <button onClick={() => setSel(t.id)} className={`w-full px-4 py-3 text-left hover:bg-brand-50 ${sel === t.id ? "bg-brand-50" : ""}`}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium">{t.student}</span>
                    {t.unread > 0 && <span className="rounded-full bg-brand-600 px-2 text-xs text-white">{t.unread}</span>}
                  </div>
                  {t.subject && <div className="truncate text-xs text-ink-soft">{t.subject}</div>}
                  <div className="truncate text-xs text-ink-faint">{t.last_message ?? "No messages"}</div>
                </button>
              </li>
            ))}
          </ul>
        )}</Loading>
      </div>
      <div className="card min-h-[300px]">{sel ? <ThreadView id={sel} onChanged={refresh} /> : <p className="py-16 text-center text-sm text-ink-faint">Select a conversation.</p>}</div>
      {newOpen && <NewThread dir={dir} onClose={() => setNewOpen(false)} onCreated={(id) => { setNewOpen(false); setSel(id); refresh(); }} />}
    </div>
  );
}

function ThreadView({ id, onChanged }: { id: string; onChanged: () => void }) {
  const qc = useQueryClient();
  const run = useAction();
  const [text, setText] = useState("");
  const q = useGet<ThreadDetail>(["thread", id], `/messages/threads/${id}`);
  const [marked, setMarked] = useState<string>("");
  if (q.data && marked !== id + q.data.messages.length) {
    setMarked(id + q.data.messages.length);
    if (q.data.messages.some((m) => !m.mine && !m.read_at)) api.post(`/messages/threads/${id}/read`).then(onChanged).catch(() => undefined);
  }
  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    if (await run(() => api.post(`/messages/threads/${id}/messages`, { body: text.trim() }), "Sent")) {
      setText(""); qc.invalidateQueries({ queryKey: ["thread", id] }); onChanged();
    }
  };
  return (
    <Loading q={q}>{(t) => (
      <div className="flex h-full flex-col">
        <div className="mb-3 flex items-center gap-2"><h3 className="font-display text-lg text-brand-900">{t.subject ?? "Conversation"}</h3>{t.status !== "open" && <Badge tone="neutral">closed</Badge>}</div>
        <div className="mb-3 max-h-[45vh] flex-1 space-y-2 overflow-y-auto">
          {t.messages.map((m) => (
            <div key={m.id} className={`flex ${m.mine ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[80%] rounded-xl px-3 py-2 text-sm ${m.mine ? "bg-brand-600 text-white" : "bg-black/5"}`}>
                <p className="whitespace-pre-wrap">{m.body}</p>
                <p className={`mt-1 text-[10px] ${m.mine ? "text-white/70" : "text-ink-faint"}`}>{fmtDateTime(m.sent_at)}</p>
              </div>
            </div>
          ))}
        </div>
        {t.status === "open" ? (
          <form onSubmit={send} className="flex gap-2">
            <input className="input" value={text} maxLength={4000} placeholder="Write a message" onChange={(e) => setText(e.target.value)} />
            <button className="btn-primary" disabled={!text.trim()}><Send className="h-4 w-4" /></button>
          </form>
        ) : <p className="text-sm text-ink-faint">This conversation is closed.</p>}
      </div>
    )}</Loading>
  );
}

function NewThread({ dir, onClose, onCreated }: { dir: Dir; onClose: () => void; onCreated: (id: string) => void }) {
  const run = useAction();
  const [student, setStudent] = useState("");
  const [teacher, setTeacher] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    let id = "";
    const ok = await run(async () => {
      const { data } = await api.post<{ id: string }>("/messages/threads", {
        student_id: student, teacher_id: dir.parent ? teacher : null, subject: subject || null, body,
      });
      id = data.id;
    }, "Message sent");
    if (ok) onCreated(id);
  };
  return (
    <Modal title="New message" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <SelectInput label={dir.parent ? "Child" : "Student"} value={student} onChange={(v) => { setStudent(v); setTeacher(""); }} options={dir.students} required />
        {dir.parent && <SelectInput label="Teacher" value={teacher} onChange={setTeacher} options={dir.teachersByChild[student] ?? []} placeholder={student ? "Select teacher" : "Choose a child first"} required />}
        <TextInput label="Subject (optional)" value={subject} onChange={setSubject} />
        <TextArea label="Message" value={body} onChange={setBody} rows={4} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!body.trim()}>Send</button></div>
      </form>
    </Modal>
  );
}

function Meetings({ dir }: { dir: Dir }) {
  const qc = useQueryClient();
  const run = useAction();
  const q = useGet<{ items: Meeting[] }>(["meetings"], "/meetings");
  const [req, setReq] = useState(false);
  const [resched, setResched] = useState<Meeting | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["meetings"] });
  const patch = async (m: Meeting, body: Record<string, unknown>, msg: string) => { if (await run(() => api.patch(`/meetings/${m.id}`, body), msg)) refresh(); };
  return (
    <>
      {dir.parent && <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setReq(true)}><Plus className="mr-1 h-4 w-4" />Request meeting</button></div>}
      <Loading q={q}>{(d) => d.items.length === 0 ? <div className="card text-center text-sm text-ink-faint">No meeting requests.</div> : (
        <div className="space-y-3">
          {d.items.map((m) => {
            const open = m.status === "requested" || m.status === "confirmed";
            return (
              <div key={m.id} className="card flex flex-wrap items-center justify-between gap-3">
                <div className="text-sm">
                  <div className="flex items-center gap-2 font-medium">{dir.studentNames[m.student_id] ?? "Student"}{!dir.parent ? "" : dir.teacherNames[m.teacher_id] ? ` with ${dir.teacherNames[m.teacher_id]}` : ""}<Badge>{m.status}</Badge></div>
                  <div className="text-ink-soft">{m.status === "confirmed" ? `Confirmed: ${fmtDateTime(m.confirmed_slot)}` : `Requested: ${fmtDateTime(m.requested_slot)}`} · {m.mode.replace("_", " ")}</div>
                  {m.purpose && <div className="text-xs text-ink-faint">{m.purpose}</div>}
                </div>
                <div className="flex flex-wrap gap-2">
                  {!dir.parent && m.status === "requested" && <>
                    <button className="btn-primary" onClick={() => patch(m, { status: "confirmed" }, "Meeting confirmed")}>Accept</button>
                    <button className="btn-ghost" onClick={() => setResched(m)}>Propose other time</button>
                    <button className="btn-ghost text-red-600" onClick={() => patch(m, { status: "declined" }, "Meeting declined")}>Decline</button>
                  </>}
                  {!dir.parent && m.status === "confirmed" && <>
                    <button className="btn-ghost" onClick={() => setResched(m)}>Reschedule</button>
                    <button className="btn-primary" onClick={() => patch(m, { status: "completed" }, "Marked completed")}>Mark completed</button>
                  </>}
                  {open && <button className="btn-ghost text-red-600" onClick={() => patch(m, { status: "cancelled" }, "Meeting cancelled")}>Cancel</button>}
                </div>
              </div>
            );
          })}
        </div>
      )}</Loading>
      {req && <RequestMeeting dir={dir} onClose={() => setReq(false)} onDone={() => { setReq(false); refresh(); }} />}
      {resched && <Reschedule m={resched} onClose={() => setResched(null)} onDone={() => { setResched(null); refresh(); }} />}
    </>
  );
}

function RequestMeeting({ dir, onClose, onDone }: { dir: Dir; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [f, setF] = useState({ student_id: "", teacher_id: "", slot: "", mode: "in_person", purpose: "" });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await run(() => api.post("/meetings", { student_id: f.student_id, teacher_id: f.teacher_id, requested_slot: toIso(f.slot), mode: f.mode, purpose: f.purpose || null }), "Meeting requested")) onDone();
  };
  return (
    <Modal title="Request a meeting" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <SelectInput label="Child" value={f.student_id} onChange={(v) => setF({ ...f, student_id: v, teacher_id: "" })} options={dir.students} required />
        <SelectInput label="Teacher" value={f.teacher_id} onChange={(v) => setF({ ...f, teacher_id: v })} options={dir.teachersByChild[f.student_id] ?? []} required />
        <TextInput label="Preferred date and time" type="datetime-local" value={f.slot} onChange={(v) => setF({ ...f, slot: v })} required />
        <SelectInput label="Mode" value={f.mode} onChange={(v) => setF({ ...f, mode: v })} options={[{ value: "in_person", label: "In person" }, { value: "phone", label: "Phone" }, { value: "video", label: "Video" }]} required />
        <TextArea label="Purpose" value={f.purpose} onChange={(v) => setF({ ...f, purpose: v })} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Send request</button></div>
      </form>
    </Modal>
  );
}

function Reschedule({ m, onClose, onDone }: { m: Meeting; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [slot, setSlot] = useState(toLocalInput(m.confirmed_slot ?? m.requested_slot));
  const [notes, setNotes] = useState(m.notes ?? "");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await run(() => api.patch(`/meetings/${m.id}`, { status: "confirmed", confirmed_slot: toIso(slot), notes: notes || null }), "Meeting confirmed for new time")) onDone();
  };
  return (
    <Modal title="Confirm at a different time" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="New date and time" type="datetime-local" value={slot} onChange={setSlot} required />
        <TextArea label="Note to parent (optional)" value={notes} onChange={setNotes} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Confirm</button></div>
      </form>
    </Modal>
  );
}
