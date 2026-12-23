import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { DataTable, Loading, Modal, SelectInput, Tabs, TextInput, useAction, useGet, fmtDate, today, opts } from "@/components/kit";
import { Empty, ErrorBox, PageHeader, Section } from "@/components/ui";
import { ChildPicker, DAY_NAMES, DateInput, Pick, Toolbar, hhmm, useChild, useChildSection, useSectionOptions, useTeachers, type Opt } from "../attendance/shared";

interface Entry { id: string; subject_id: string; subject: string; teacher_id: string; teacher: string; section_id: string; section: string; grade: string; room: string | null }
interface Slot { period_id: number; period: string; period_type: string; start_time: string; end_time: string; entry: Entry | null }
interface Grid { periods: { id: number; name: string }[]; days: { day_of_week: number; day: string; periods: Slot[] }[]; total_entries: number }
interface Period { id: number; name: string; start_time: string; end_time: string; period_type: string; sort_order: number }

export default function TimetablePage() {
  const { persona, can } = useAuth();
  return (
    <div>
      <PageHeader title="Timetable" subtitle={persona === "parent" ? "Your child's weekly timetable" : persona === "admin" ? "Periods, weekly grids and substitutions" : "Your weekly schedule"} />
      {persona === "parent" ? <ParentView /> : persona === "teacher" && !can("timetable:manage") ? <TeacherView /> : <AdminView />}
    </div>
  );
}

/* ---------- weekly grid (periods as rows, days as columns) ---------- */
const SUBJECT_TONES = [
  "bg-emerald-50 border-emerald-200 text-emerald-900", "bg-sky-50 border-sky-200 text-sky-900", "bg-amber-50 border-amber-200 text-amber-900",
  "bg-rose-50 border-rose-200 text-rose-900", "bg-violet-50 border-violet-200 text-violet-900", "bg-teal-50 border-teal-200 text-teal-900",
  "bg-orange-50 border-orange-200 text-orange-900", "bg-indigo-50 border-indigo-200 text-indigo-900",
];
const toneFor = (name: string) => SUBJECT_TONES[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % SUBJECT_TONES.length];

function GridTable({ grid, onCell, showSection }: { grid: Grid; onCell?: (day: number, slot: Slot) => void; showSection?: boolean }) {
  if (grid.days.length === 0 || grid.periods.length === 0) return <Empty>No periods are set up yet.</Empty>;
  const rows = grid.days[0].periods;
  const todayDow = new Date().getDay() === 0 ? 7 : new Date().getDay();
  // Sunday is an off day unless a lesson has been scheduled on it.
  const isOff = (d: Grid["days"][number]) => d.day_of_week === 7 && d.periods.every((p) => !p.entry);
  return (
    <div className="overflow-x-auto rounded-2xl border border-black/10 bg-white p-4 shadow-sm md:p-6">
      <table className="w-full min-w-[1040px] table-fixed border-separate" style={{ borderSpacing: "6px" }}>
        <thead>
          <tr>
            <th className="w-28 px-3 pb-3 text-left text-xs font-medium uppercase tracking-wide text-ink-soft">Period</th>
            {grid.days.map((d) => (
              <th key={d.day_of_week} className={`rounded-xl px-3 py-3 text-center text-sm font-semibold ${d.day_of_week === todayDow ? "bg-brand-600 text-white" : isOff(d) ? "bg-black/5 text-ink-faint" : "bg-brand-50 text-brand-900"}`}>
                {d.day}
                {d.day_of_week === todayDow && <div className="text-[10px] font-normal uppercase tracking-wider text-white/80">Today</div>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((p, ri) => (
            <tr key={p.period_id} className="align-stretch">
              <td className="whitespace-nowrap px-3 py-2">
                <div className="text-sm font-semibold text-brand-900">{p.period}</div>
                <div className="text-xs text-ink-faint">{hhmm(p.start_time)}–{hhmm(p.end_time)}</div>
              </td>
              {grid.days.map((d) => {
                const slot = d.periods[ri];
                if (slot.period_type !== "class")
                  return <td key={d.day_of_week} className="rounded-xl bg-black/[0.04] px-3 py-3 text-center text-xs font-medium uppercase tracking-wide text-ink-faint">{slot.period_type}</td>;
                const e = slot.entry;
                if (!e && isOff(d) && !onCell) return <td key={d.day_of_week} className="rounded-xl bg-black/[0.03] px-3 py-4 text-center text-xs text-ink-faint">Off</td>;
                return (
                  <td key={d.day_of_week} onClick={onCell ? () => onCell(d.day_of_week, slot) : undefined} className="p-0 align-top">
                    {e ? (
                      <div className={`h-full min-h-[72px] rounded-xl border px-3 py-2.5 ${toneFor(e.subject)} ${onCell ? "cursor-pointer transition hover:shadow-md" : ""}`}>
                        <div className="text-sm font-semibold leading-tight">{e.subject}</div>
                        <div className="mt-1 text-xs opacity-75">{showSection ? `${e.grade} ${e.section}` : e.teacher}{e.room ? ` · ${e.room}` : ""}</div>
                      </div>
                    ) : (
                      <div className={`flex min-h-[72px] items-center justify-center rounded-xl border border-dashed border-black/10 text-xs text-ink-faint ${onCell ? "cursor-pointer hover:border-brand-500 hover:bg-brand-50 hover:text-brand-700" : ""}`}>{onCell ? "+ Add lesson" : "–"}</div>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------- parent ---------- */
function ParentView() {
  const { children, id, setId } = useChild();
  const { sectionId, isLoading } = useChildSection(id);
  const q = useGet<Grid>(["tt-section"], `/timetable/sections/${sectionId}`, {}, !!sectionId);
  return (
    <div>
      <ChildPicker children={children} value={id} onChange={setId} />
      {id && !isLoading && !sectionId && <Empty>This child is not enrolled in a class yet.</Empty>}
      {sectionId && <Loading q={q}>{(g) => <GridTable grid={g} />}</Loading>}
    </div>
  );
}

/* ---------- teacher ---------- */
interface MyItem { entry_id: string; date: string; period: string; start_time: string; end_time: string; subject: string; section: string; grade: string; room: string | null; is_today: boolean; substitution: { type: string; teacher_name?: string | null; reason?: string | null } | null }
interface MyWeek { week_start: string; week_end: string; days: { date: string; day_of_week: number; periods: MyItem[] }[] }

function TeacherView() {
  const [tab, setTab] = useState("mine");
  return (
    <>
      <Tabs tabs={[{ id: "mine", label: "My timetable" }, { id: "section", label: "Class timetable" }]} value={tab} onChange={setTab} />
      {tab === "mine" ? <MyTimetable /> : <SectionGrid editable={false} />}
    </>
  );
}

function MyTimetable() {
  const [week, setWeek] = useState(today());
  const q = useGet<MyWeek>(["tt-mine"], "/teachers/me/timetable", { week });
  return (
    <div>
      <Toolbar><DateInput label="Week containing" value={week} onChange={setWeek} /></Toolbar>
      <Loading q={q}>{(w) => (
        <>
          <p className="mb-3 text-sm text-ink-soft">{fmtDate(w.week_start)} – {fmtDate(w.week_end)}</p>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {w.days.map((d) => (
              <Section key={d.date} title={`${DAY_NAMES[d.day_of_week]} · ${fmtDate(d.date)}`}>
                {d.periods.length === 0 ? <Empty>No lessons.</Empty> : (
                  <ul className="space-y-2">{d.periods.map((p) => (
                    <li key={`${p.entry_id}${p.date}`} className={`rounded-lg border px-3 py-2 text-sm ${p.substitution?.type === "substituted_out" ? "border-black/10 bg-black/5 text-ink-faint line-through" : p.is_today ? "border-brand-500 bg-brand-50" : "border-black/10"}`}>
                      <div className="flex justify-between gap-2"><span className="font-medium">{p.subject}</span><span className="text-xs">{hhmm(p.start_time)}–{hhmm(p.end_time)}</span></div>
                      <div className="text-xs text-ink-soft">{p.period} · {p.grade} {p.section}{p.room ? ` · ${p.room}` : ""}</div>
                      {p.substitution?.type === "covering" && <div className="mt-1 text-xs font-medium text-amber-900">Covering{p.substitution.reason ? `: ${p.substitution.reason}` : ""}</div>}
                      {p.substitution?.type === "substituted_out" && <div className="mt-1 text-xs no-underline">Covered by {p.substitution.teacher_name ?? "a substitute"}</div>}
                    </li>))}</ul>)}
              </Section>))}
          </div>
        </>)}</Loading>
    </div>
  );
}

/* ---------- admin ---------- */
function AdminView() {
  const { can } = useAuth();
  const manage = can("timetable:manage");
  const [tab, setTab] = useState("section");
  const tabs = [{ id: "section", label: "Section timetable" }, { id: "teacher", label: "Teacher timetable" }, { id: "free", label: "Free teachers" },
    ...(manage ? [{ id: "periods", label: "Periods" }, { id: "subs", label: "Substitutions" }] : [])];
  return (
    <>
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "section" && <SectionGrid editable={manage} />}
      {tab === "teacher" && <TeacherGrid />}
      {tab === "free" && <FreeTeachers />}
      {tab === "periods" && <Periods />}
      {tab === "subs" && <Substitutions />}
    </>
  );
}

function SectionGrid({ editable }: { editable: boolean }) {
  const { options, rows } = useSectionOptions();
  const [section, setSection] = useState("");
  useEffect(() => { if (!section && options[0]) setSection(options[0].value); }, [options, section]);
  const q = useGet<Grid>(["tt-section"], `/timetable/sections/${section}`, {}, !!section);
  const [cell, setCell] = useState<{ day: number; slot: Slot } | null>(null);
  const gradeId = rows.find((r) => r.id === section)?.grade_id;
  const qc = useQueryClient();
  return (
    <div>
      <Toolbar><Pick label="Section" value={section} onChange={setSection} options={options} /></Toolbar>
      {section && <Loading q={q}>{(g) => <GridTable grid={g} onCell={editable ? (day, slot) => setCell({ day, slot }) : undefined} />}</Loading>}
      {cell && gradeId != null && <CellModal sectionId={section} gradeId={gradeId} cell={cell} onClose={() => setCell(null)} onDone={() => { setCell(null); qc.invalidateQueries({ queryKey: ["tt-section"] }); }} />}
      {editable && <p className="mt-2 text-xs text-ink-faint">Click a class period to add or change a lesson. Teacher and subject clashes are checked by the server.</p>}
    </div>
  );
}

function CellModal({ sectionId, gradeId, cell, onClose, onDone }: { sectionId: string; gradeId: number; cell: { day: number; slot: Slot }; onClose: () => void; onDone: () => void }) {
  const e = cell.slot.entry;
  const run = useAction();
  const subjects = useGet<{ items: { subject_id: string; name: string }[] }>(["grade-subjects"], `/grades/${gradeId}/subjects`);
  const teachers = useTeachers();
  const [subject, setSubject] = useState(e?.subject_id ?? "");
  const [teacher, setTeacher] = useState(e?.teacher_id ?? "");
  const [room, setRoom] = useState(e?.room ?? "");
  const eligible = teachers.items.filter((t) => t.grade_ids.includes(gradeId) || t.id === e?.teacher_id);
  const teacherOpts: Opt[] = eligible.map((t) => ({ value: t.id, label: `${t.first_name} ${t.last_name}` }));
  const save = async () => {
    const ok = await run(() => e
      ? api.patch(`/timetable/entries/${e.id}`, { subject_id: subject, teacher_id: teacher, room: room || null })
      : api.post("/timetable/entries", { section_id: sectionId, day_of_week: cell.day, period_id: cell.slot.period_id, subject_id: subject, teacher_id: teacher, room: room || null }), "Lesson saved");
    if (ok) onDone();
  };
  return (
    <Modal open title={`${DAY_NAMES[cell.day]} · ${cell.slot.period}`} onClose={onClose}>
      <div className="space-y-3">
        <SelectInput label="Subject" value={subject} onChange={setSubject} options={opts(subjects.data?.items, (s) => s.subject_id, (s) => s.name)} />
        <SelectInput label="Teacher" value={teacher} onChange={setTeacher} options={teacherOpts} />
        <TextInput label="Room" value={room} onChange={setRoom} />
        <div className="flex justify-between gap-2">
          {e ? <button className="btn-ghost text-red-700" onClick={async () => { if (confirm("Remove this lesson?") && await run(() => api.delete(`/timetable/entries/${e.id}`), "Lesson removed")) onDone(); }}>Remove</button> : <span />}
          <div className="flex gap-2"><button className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!subject || !teacher} onClick={save}>Save</button></div>
        </div>
      </div>
    </Modal>
  );
}

function TeacherGrid() {
  const teachers = useTeachers();
  const [t, setT] = useState("");
  const q = useGet<Grid>(["tt-teacher"], `/timetable/teachers/${t}`, {}, !!t);
  return (
    <div>
      <Toolbar><Pick label="Teacher" value={t} onChange={setT} options={teachers.options} /></Toolbar>
      {t && <Loading q={q}>{(g) => <GridTable grid={g} showSection />}</Loading>}
    </div>
  );
}

function FreeTeachers() {
  const periods = useGet<{ items: Period[] }>(["periods"], "/periods");
  const [date, setDate] = useState(today());
  const [period, setPeriod] = useState("");
  const q = useGet<{ items: { teacher_id: string; name: string; category: string }[] }>(["free-teachers"], "/timetable/free-teachers", { date, period_id: period }, !!period);
  return (
    <div>
      <Toolbar><DateInput label="Date" value={date} onChange={setDate} /><Pick label="Period" value={period} onChange={setPeriod} options={opts(periods.data?.items.filter((p) => p.period_type === "class"), (p) => String(p.id), (p) => `${p.name} (${hhmm(p.start_time)})`)} /></Toolbar>
      {period && <Loading q={q}>{(d) => <div className="card"><DataTable rows={d.items} rowKey={(r) => r.teacher_id} empty="Every teacher is busy in this period." columns={[{ header: "Teacher", cell: (r) => r.name }, { header: "Category", cell: (r) => r.category.replace(/_/g, " ") }]} /></div>}</Loading>}
    </div>
  );
}

function Periods() {
  const q = useGet<{ items: Period[] }>(["periods"], "/periods");
  const [edit, setEdit] = useState<Partial<Period> | null>(null);
  const run = useAction();
  const qc = useQueryClient();
  const refresh = () => { qc.invalidateQueries({ queryKey: ["periods"] }); qc.invalidateQueries({ queryKey: ["tt-section"] }); };
  return (
    <div>
      <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setEdit({ period_type: "class", sort_order: (q.data?.items.length ?? 0) + 1 })}>Add period</button></div>
      <Loading q={q}>{(d) => <div className="card"><DataTable rows={d.items} rowKey={(r) => String(r.id)} empty="No periods yet." columns={[
        { header: "Order", cell: (r) => r.sort_order }, { header: "Name", cell: (r) => r.name }, { header: "Time", cell: (r) => `${hhmm(r.start_time)}–${hhmm(r.end_time)}` }, { header: "Type", cell: (r) => <span className="capitalize">{r.period_type}</span> },
        { header: "", cell: (r) => <div className="flex gap-1"><button className="btn-ghost !py-1" onClick={() => setEdit(r)}>Edit</button><button className="btn-ghost !py-1 text-red-700" onClick={async () => { if (confirm(`Delete ${r.name}?`) && await run(() => api.delete(`/periods/${r.id}`), "Period deleted")) refresh(); }}>Delete</button></div> }]} /></div>}</Loading>
      {edit && <PeriodModal p={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); refresh(); }} />}
    </div>
  );
}

function PeriodModal({ p, onClose, onDone }: { p: Partial<Period>; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [f, setF] = useState({ name: p.name ?? "", start_time: hhmm(p.start_time), end_time: hhmm(p.end_time), period_type: p.period_type ?? "class", sort_order: String(p.sort_order ?? 0) });
  const set = (k: keyof typeof f) => (v: string) => setF((s) => ({ ...s, [k]: v }));
  return (
    <Modal open title={p.id ? "Edit period" : "Add period"} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); const body = { ...f, sort_order: Number(f.sort_order) }; if (await run(() => p.id ? api.patch(`/periods/${p.id}`, body) : api.post("/periods", body), "Period saved")) onDone(); }}>
        <TextInput label="Name" value={f.name} onChange={set("name")} required />
        <div className="grid grid-cols-2 gap-3"><TextInput label="Starts" type="time" value={f.start_time} onChange={set("start_time")} required /><TextInput label="Ends" type="time" value={f.end_time} onChange={set("end_time")} required /></div>
        <SelectInput label="Type" value={f.period_type} onChange={set("period_type")} options={["class", "break", "lunch", "assembly"].map((v) => ({ value: v, label: v }))} />
        <TextInput label="Sort order" type="number" value={f.sort_order} onChange={set("sort_order")} required />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Save</button></div>
      </form>
    </Modal>
  );
}

interface Created { id: string; date: string; label: string; substitute: string; reason: string | null }

function Substitutions() {
  const { options, rows } = useSectionOptions();
  const teachers = useTeachers();
  const run = useAction();
  const [section, setSection] = useState("");
  const [date, setDate] = useState(today());
  const [entryId, setEntryId] = useState("");
  const [sub, setSub] = useState("");
  const [reason, setReason] = useState("");
  const [made, setMade] = useState<Created[]>([]);
  const grid = useGet<Grid>(["tt-section"], `/timetable/sections/${section}`, {}, !!section);
  const dow = new Date(`${date}T00:00:00`).getDay() || 7;
  const lessons = (grid.data?.days.find((d) => d.day_of_week === dow)?.periods ?? []).filter((s) => s.entry);
  const chosen = lessons.find((s) => s.entry!.id === entryId);
  const gradeId = rows.find((r) => r.id === section)?.grade_id;
  const free = useGet<{ items: { teacher_id: string; name: string }[] }>(["free-teachers"], "/timetable/free-teachers", { date, period_id: chosen?.period_id, grade_id: gradeId }, !!chosen);
  useEffect(() => { setEntryId(""); setSub(""); }, [section, date]);
  const lbl = (id: string) => teachers.options.find((o) => o.value === id)?.label ?? "";
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Section title="Arrange a substitute">
        <div className="space-y-3">
          <Pick label="Section" value={section} onChange={setSection} options={options} />
          <DateInput label="Date" value={date} onChange={setDate} />
          {dow > 6 ? <p className="text-sm text-ink-soft">Sunday is not a school day.</p> : section && (grid.isLoading ? <p className="text-sm text-ink-soft">Loading lessons…</p> : grid.error ? <ErrorBox message={errorMessage(grid.error)} /> : (
            <SelectInput label="Lesson to cover" value={entryId} onChange={setEntryId} placeholder={lessons.length ? "Select lesson…" : "No lessons on this day"} options={lessons.map((s) => ({ value: s.entry!.id, label: `${s.period}: ${s.entry!.subject} (${s.entry!.teacher})` }))} />))}
          {chosen && <>
            <SelectInput label="Substitute (free teachers)" value={sub} onChange={setSub} placeholder={free.isLoading ? "Loading…" : "Select teacher…"} options={opts(free.data?.items, (t) => t.teacher_id, (t) => t.name)} />
            <TextInput label="Reason" value={reason} onChange={setReason} />
            <button className="btn-primary" disabled={!sub} onClick={async () => {
              const body = { timetable_entry_id: entryId, date, substitute_teacher_id: sub, reason: reason || null };
              let id = "";
              const ok = await run(async () => { id = (await api.post<{ id: string }>("/timetable/substitutions", body)).data.id; }, "Substitution saved");
              if (ok) { setMade((m) => [{ id, date, label: `${chosen.period}: ${chosen.entry!.subject}, ${chosen.entry!.teacher}`, substitute: lbl(sub) || free.data?.items.find((t) => t.teacher_id === sub)?.name || "", reason: reason || null }, ...m]); setSub(""); setReason(""); }
            }}>Save substitution</button>
          </>}
        </div>
      </Section>
      <Section title="Created in this session">
        {made.length === 0 ? <Empty>Substitutions you create appear here so you can undo them. Teachers see theirs on My timetable.</Empty> : (
          <ul className="space-y-2">{made.map((m) => (
            <li key={m.id} className="flex items-start justify-between gap-2 rounded-lg border border-black/10 px-3 py-2 text-sm">
              <div><div className="font-medium">{fmtDate(m.date)} · {m.label}</div><div className="text-xs text-ink-soft">Covered by {m.substitute}{m.reason ? ` · ${m.reason}` : ""}</div></div>
              <button className="btn-ghost !py-1 text-red-700" onClick={async () => { if (await run(() => api.delete(`/timetable/substitutions/${m.id}`), "Substitution removed")) setMade((x) => x.filter((y) => y.id !== m.id)); }}>Remove</button>
            </li>))}</ul>)}
      </Section>
    </div>
  );
}
