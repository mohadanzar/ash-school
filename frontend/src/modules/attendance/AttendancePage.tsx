import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, Checkbox, DataTable, Loading, Modal, SelectInput, Tabs, TextArea, TextInput, useAction, useGet, today } from "@/components/kit";
import { Empty, PageHeader, Section, Spinner, Stat } from "@/components/ui";
import { ChildPicker, DateInput, Pick, Toolbar, useChild, useSectionOptions } from "./shared";

const STATUSES = ["present", "absent", "late", "half_day", "excused"] as const;
type St = (typeof STATUSES)[number];
const label: Record<string, string> = { present: "Present", absent: "Absent", late: "Late", half_day: "Half day", excused: "Leave" };
const tone: Record<string, string> = { present: "bg-brand-600 text-white", absent: "bg-red-600 text-white", late: "bg-amber-500 text-white", half_day: "bg-sky-600 text-white", excused: "bg-slate-500 text-white" };

interface RosterItem { enrollment_id: string; student_id: string; roll_number: number | null; name: string; record_id: string | null; status: St | null; remarks: string | null }
interface Roster { submitted: boolean; submitted_at: string | null; is_holiday: boolean; holiday_name: string | null; can_mark: boolean; items: RosterItem[] }

export default function AttendancePage() {
  const { persona } = useAuth();
  return (
    <div>
      <PageHeader title="Attendance" subtitle={persona === "parent" ? "Your child's attendance" : "Mark, review and correct daily attendance"} />
      {persona === "parent" ? <ParentView /> : <StaffView />}
    </div>
  );
}

function StaffView() {
  const { can } = useAuth();
  const [tab, setTab] = useState("mark");
  const tabs = [{ id: "mark", label: "Mark attendance" }, { id: "register", label: "Monthly register" }, ...(can("attendance:report") ? [{ id: "daily", label: "Daily report" }, { id: "defaulters", label: "Low attendance" }] : [])];
  return (
    <>
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "mark" && <MarkTab />}
      {tab === "register" && <RegisterTab />}
      {tab === "daily" && <DailyTab />}
      {tab === "defaulters" && <DefaultersTab />}
    </>
  );
}

function MarkTab() {
  const { options, loading } = useSectionOptions();
  const { can, me } = useAuth();
  const [section, setSection] = useState("");
  const [date, setDate] = useState(today());
  const roster = useGet<Roster>(["att-roster"], `/attendance/sections/${section}`, { date }, !!section);
  const run = useAction();
  const qc = useQueryClient();
  const [marks, setMarks] = useState<Record<string, { status: St; remarks: string }>>({});
  const [fix, setFix] = useState<RosterItem | null>(null);

  useEffect(() => {
    if (!section) { const cs = (me as unknown as { coordinator_section?: { section_id: string } } | null)?.coordinator_section; setSection(cs?.section_id ?? options[0]?.value ?? ""); }
  }, [options, me, section]);

  useEffect(() => {
    if (!roster.data) return;
    const m: Record<string, { status: St; remarks: string }> = {};
    roster.data.items.forEach((i) => { m[i.enrollment_id] = { status: i.status ?? "present", remarks: i.remarks ?? "" }; });
    setMarks(m);
  }, [roster.data]);

  const counts = useMemo(() => { const c: Record<string, number> = {}; Object.values(marks).forEach((m) => { c[m.status] = (c[m.status] ?? 0) + 1; }); return c; }, [marks]);
  const set = (id: string, patch: Partial<{ status: St; remarks: string }>) => setMarks((s) => ({ ...s, [id]: { ...s[id], ...patch } }));
  const allPresent = () => setMarks((s) => Object.fromEntries(Object.entries(s).map(([k, v]) => [k, { ...v, status: "present" as St }])));
  const submit = async () => {
    const ok = await run(() => api.post(`/attendance/sections/${section}`, { date, records: Object.entries(marks).map(([enrollment_id, m]) => ({ enrollment_id, status: m.status, remarks: m.remarks || null })) }), "Attendance submitted");
    if (ok) qc.invalidateQueries({ queryKey: ["att-roster"] });
  };

  return (
    <div>
      <Toolbar>
        <Pick label="Section" value={section} onChange={setSection} options={options} />
        <DateInput label="Date" value={date} onChange={setDate} />
      </Toolbar>
      {loading && <Spinner />}
      {!section && !loading && <Empty>No sections available to you.</Empty>}
      {section && <Loading q={roster}>{(r) => (
        <div className="card">
          {r.is_holiday && <p className="mb-3 rounded-lg bg-amber-500/20 px-3 py-2 text-sm text-amber-900">Holiday: {r.holiday_name}</p>}
          {r.submitted && <p className="mb-3 text-sm text-ink-soft">Already submitted{r.submitted_at ? ` on ${new Date(r.submitted_at).toLocaleString("en-IN")}` : ""}. Saving again updates the records.</p>}
          {!r.can_mark && <p className="mb-3 rounded-lg bg-black/5 px-3 py-2 text-sm text-ink-soft">View only: only the class coordinator can mark this section.</p>}
          {r.items.length === 0 ? <Empty>No students in this section.</Empty> : (
            <>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap gap-2 text-xs">{STATUSES.map((s) => <span key={s} className="rounded-full bg-black/5 px-2 py-1">{label[s]}: {counts[s] ?? 0}</span>)}</div>
                {r.can_mark && <button className="btn-ghost border border-black/10" onClick={allPresent}>Mark all present</button>}
              </div>
              <div className="overflow-x-auto"><table className="w-full">
                <thead><tr><th className="th">Roll</th><th className="th">Student</th><th className="th">Status</th><th className="th">Remarks</th>{r.submitted && can("attendance:update") && <th className="th" />}</tr></thead>
                <tbody>{r.items.map((i) => { const m = marks[i.enrollment_id]; if (!m) return null; return (
                  <tr key={i.enrollment_id} className="border-t border-black/5">
                    <td className="td">{i.roll_number ?? "–"}</td><td className="td font-medium">{i.name}</td>
                    <td className="td"><div className="flex flex-wrap gap-1">{STATUSES.map((s) => (
                      <button key={s} disabled={!r.can_mark} onClick={() => set(i.enrollment_id, { status: s })} className={`rounded-md px-2 py-1 text-xs ${m.status === s ? tone[s] : "bg-black/5 text-ink-soft hover:bg-black/10"} disabled:cursor-default`}>{label[s]}</button>))}</div></td>
                    <td className="td"><input className="input !py-1" disabled={!r.can_mark} maxLength={255} value={m.remarks} onChange={(e) => set(i.enrollment_id, { remarks: e.target.value })} /></td>
                    {r.submitted && can("attendance:update") && <td className="td">{i.record_id && <button className="btn-ghost !py-1 text-xs" onClick={() => setFix(i)}>Correct</button>}</td>}
                  </tr>); })}</tbody></table></div>
              {r.can_mark && <div className="mt-4 flex justify-end"><button className="btn-primary" onClick={submit}>{r.submitted ? "Update attendance" : "Submit attendance"}</button></div>}
            </>
          )}
        </div>
      )}</Loading>}
      {fix && <CorrectModal item={fix} onClose={() => setFix(null)} onDone={() => { setFix(null); qc.invalidateQueries({ queryKey: ["att-roster"] }); }} />}
    </div>
  );
}

function CorrectModal({ item, onClose, onDone }: { item: RosterItem; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [status, setStatus] = useState<string>(item.status ?? "present");
  const [remarks, setRemarks] = useState(item.remarks ?? "");
  const [reason, setReason] = useState("");
  return (
    <Modal open title={`Correct attendance: ${item.name}`} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.patch(`/attendance/${item.record_id}`, { status, remarks: remarks || null, reason }), "Record corrected")) onDone(); }}>
        <SelectInput label="Status" value={status} onChange={setStatus} options={STATUSES.map((s) => ({ value: s, label: label[s] }))} />
        <TextInput label="Remarks" value={remarks} onChange={setRemarks} />
        <TextInput label="Reason for correction" value={reason} onChange={setReason} required hint="At least 3 characters. Recorded in the audit log." />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={reason.trim().length < 3}>Save correction</button></div>
      </form>
    </Modal>
  );
}

interface Register { school_days: string[]; items: { enrollment_id: string; roll_number: number | null; name: string; days: Record<string, string>; present: number; absent: number; percentage: number | null }[] }
const short: Record<string, string> = { present: "P", absent: "A", late: "L", half_day: "H", excused: "E" };

function RegisterTab() {
  const { options } = useSectionOptions();
  const [section, setSection] = useState("");
  const [month, setMonth] = useState(today().slice(0, 7));
  useEffect(() => { if (!section && options[0]) setSection(options[0].value); }, [options, section]);
  const q = useGet<Register>(["att-register"], `/attendance/sections/${section}/summary`, { month }, !!section && !!month);
  return (
    <div>
      <Toolbar><Pick label="Section" value={section} onChange={setSection} options={options} /><div><label className="label">Month</label><input type="month" className="input" value={month} onChange={(e) => setMonth(e.target.value)} /></div></Toolbar>
      {section && <Loading q={q}>{(r) => (
        <div className="card overflow-x-auto">
          {r.items.length === 0 ? <Empty>No students.</Empty> : r.school_days.length === 0 ? <Empty>No attendance marked this month.</Empty> : (
            <table className="w-full text-xs"><thead><tr><th className="th">Student</th>{r.school_days.map((d) => <th key={d} className="th !px-1 text-center">{d.slice(8)}</th>)}<th className="th">Present</th><th className="th">Absent</th><th className="th">%</th></tr></thead>
              <tbody>{r.items.map((i) => (
                <tr key={i.enrollment_id} className="border-t border-black/5"><td className="td whitespace-nowrap font-medium">{i.roll_number ?? ""} {i.name}</td>
                  {r.school_days.map((d) => { const s = i.days[d]; return <td key={d} className={`px-1 py-1 text-center ${s === "absent" ? "bg-red-100 text-red-800" : s === "late" ? "bg-amber-500/20" : ""}`}>{s ? short[s] : ""}</td>; })}
                  <td className="td">{i.present}</td><td className="td">{i.absent}</td><td className="td">{i.percentage ?? "–"}</td></tr>))}</tbody></table>)}
          <p className="mt-2 text-xs text-ink-faint">P present, A absent, L late, H half day, E leave.</p>
        </div>)}</Loading>}
    </div>
  );
}

interface Daily { sections_total: number; sections_submitted: number; unmarked_sections: string[]; present_percentage: number | null; items: { section_id: string; section: string; submitted: boolean; present: number; absent: number; half_day: number; excused: number; marked: number }[] }
function DailyTab() {
  const [date, setDate] = useState(today());
  const q = useGet<Daily>(["att-daily"], "/attendance/reports/daily", { date });
  return (
    <div>
      <Toolbar><DateInput label="Date" value={date} onChange={setDate} /></Toolbar>
      <Loading q={q}>{(d) => (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <Stat label="Sections submitted" value={`${d.sections_submitted}/${d.sections_total}`} tone={d.sections_submitted < d.sections_total ? "warn" : "good"} />
            <Stat label="Present" value={d.present_percentage == null ? "–" : `${d.present_percentage}%`} />
            <Stat label="Unmarked" value={d.unmarked_sections.length} hint={d.unmarked_sections.join(", ")} />
          </div>
          <Section title="By section"><DataTable rows={d.items} rowKey={(r) => r.section_id} columns={[
            { header: "Section", cell: (r) => r.section }, { header: "Status", cell: (r) => <Badge tone={r.submitted ? "good" : "warn"}>{r.submitted ? "submitted" : "pending"}</Badge> },
            { header: "Present", cell: (r) => r.present }, { header: "Absent", cell: (r) => r.absent }, { header: "Half day", cell: (r) => r.half_day }, { header: "Leave", cell: (r) => r.excused }]} /></Section>
        </div>)}</Loading>
    </div>
  );
}

interface Defaulters { items: { enrollment_id: string; name: string; section: string; days_marked: number; percentage: number | null }[] }
function DefaultersTab() {
  const { options } = useSectionOptions();
  const [threshold, setThreshold] = useState("75");
  const [section, setSection] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const q = useGet<Defaulters>(["att-def"], "/attendance/reports/defaulters", { threshold, section_id: section, from, to });
  return (
    <div>
      <Toolbar><TextInput label="Below %" type="number" value={threshold} onChange={setThreshold} /><Pick label="Section" value={section} onChange={setSection} options={options} placeholder="All sections" /><DateInput label="From" value={from} onChange={setFrom} /><DateInput label="To" value={to} onChange={setTo} /></Toolbar>
      <Loading q={q}>{(d) => <div className="card"><DataTable rows={d.items} rowKey={(r) => r.enrollment_id} empty="No students below the threshold." columns={[
        { header: "Student", cell: (r) => r.name }, { header: "Section", cell: (r) => r.section }, { header: "Days marked", cell: (r) => r.days_marked }, { header: "Attendance %", cell: (r) => <Badge tone="bad">{`${r.percentage ?? 0}%`}</Badge> }]} /></div>}</Loading>
    </div>
  );
}

interface StudentAtt { days_marked: number; counts: Record<string, number>; percentage: number | null; items: { id: string; date: string; status: string; remarks: string | null }[] }
function ParentView() {
  const { children, child, id, setId } = useChild();
  const [month, setMonth] = useState(today().slice(0, 7));
  const [showAll, setShowAll] = useState(false);
  const first = `${month}-01`;
  const last = new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).toISOString().slice(0, 10);
  const lastDay = new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).getDate();
  const year = useGet<StudentAtt>(["att-child-year"], `/attendance/students/${id}`, {}, !!id);
  const q = useGet<StudentAtt>(["att-child"], `/attendance/students/${id}`, showAll ? {} : { from: first, to: `${month}-${String(lastDay).padStart(2, "0")}` }, !!id);
  void last;
  const byDate = new Map((q.data?.items ?? []).map((i) => [i.date, i]));
  const offset = (new Date(first).getDay() + 6) % 7;
  return (
    <div>
      <ChildPicker children={children} value={id} onChange={setId} />
      {child && (
        <>
          <Loading q={year}>{(y) => (
            <div className="mb-4 grid gap-4 sm:grid-cols-4">
              <Stat label="Attendance this year" value={y.percentage == null ? "–" : `${y.percentage}%`} tone={(y.percentage ?? 100) < 75 ? "warn" : "good"} />
              <Stat label="Present" value={(y.counts.present ?? 0) + (y.counts.late ?? 0)} /><Stat label="Absent" value={y.counts.absent ?? 0} /><Stat label="Days marked" value={y.days_marked} />
            </div>)}</Loading>
          <div className="mb-3 flex flex-wrap items-end gap-4"><div><label className="label">Month</label><input type="month" className="input" value={month} onChange={(e) => setMonth(e.target.value)} /></div><Checkbox label="List the whole year" checked={showAll} onChange={setShowAll} /></div>
          <Loading q={q}>{(d) => (
            <div className="grid gap-4 lg:grid-cols-2">
              {!showAll && <Section title="Calendar"><div className="grid grid-cols-7 gap-1 text-center text-xs">
                {["M", "T", "W", "T", "F", "S", "S"].map((x, i) => <div key={i} className="font-medium text-ink-faint">{x}</div>)}
                {Array.from({ length: offset }).map((_, i) => <div key={`o${i}`} />)}
                {Array.from({ length: lastDay }).map((_, i) => { const dt = `${month}-${String(i + 1).padStart(2, "0")}`; const r = byDate.get(dt); return <div key={dt} title={r?.remarks ?? ""} className={`rounded-md py-2 ${r ? tone[r.status] : "bg-black/5 text-ink-faint"}`}>{i + 1}</div>; })}
              </div><div className="mt-3 flex flex-wrap gap-2 text-xs">{STATUSES.map((s) => <span key={s} className={`rounded px-2 py-0.5 ${tone[s]}`}>{label[s]}</span>)}</div></Section>}
              <Section title="Records"><DataTable rows={[...d.items].reverse()} rowKey={(r) => r.id} empty="No attendance recorded for this period." columns={[
                { header: "Date", cell: (r) => new Date(r.date).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }) }, { header: "Status", cell: (r) => <Badge tone={r.status === "present" ? "good" : r.status === "absent" ? "bad" : "warn"}>{r.status}</Badge> }, { header: "Remarks", cell: (r) => r.remarks ?? "" }]} /></Section>
            </div>)}</Loading>
        </>
      )}
    </div>
  );
}
