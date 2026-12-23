import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, Checkbox, DataTable, Loading, Modal, Tabs, TextInput, useAction, useGet, fmtDate } from "@/components/kit";
import { Empty } from "@/components/ui";
import { Pick, Toolbar, hhmm, useSectionOptions } from "../attendance/shared";
import type { Exam } from "./ExamsPage";

interface ExamSubject { id: string; subject_id: string; subject: string; exam_date: string | null; start_time: string | null; end_time: string | null; max_marks: number; pass_marks: number | null }
interface Schedule extends Exam { subjects: ExamSubject[] }

const tone = (s: string) => (s === "published" ? "good" : s === "draft" ? "neutral" : "warn") as "good" | "warn" | "neutral";

export default function ExamDetail({ exam, onBack, onChange }: { exam: Exam; onBack: () => void; onChange: (e: Exam) => void }) {
  const { can } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const [tab, setTab] = useState("schedule");
  const [editSubjects, setEditSubjects] = useState(false);
  const [unlock, setUnlock] = useState(false);
  const sched = useGet<Schedule>(["exam-schedule", exam.id], `/exams/${exam.id}/schedule`);
  const e = sched.data ?? exam;
  const refresh = () => { qc.invalidateQueries({ queryKey: ["exam-schedule"] }); qc.invalidateQueries({ queryKey: ["exams"] }); };
  const act = async (fn: () => Promise<{ data: Exam }>, msg: string) => {
    let out: Exam | null = null;
    if (await run(async () => { out = (await fn()).data; }, msg)) { refresh(); if (out) onChange(out); }
  };
  const publish = async () => {
    try { const r = await api.post<Exam>(`/exams/${exam.id}/publish`); onChange(r.data); refresh(); run(async () => undefined, "Results published"); }
    catch (err) {
      const msg = errorMessage(err);
      if (/missing/i.test(msg) && confirm(`${msg}. Publish anyway?`)) await act(() => api.post<Exam>(`/exams/${exam.id}/publish`, null, { params: { allow_incomplete: true } }), "Results published");
      else if (!/missing/i.test(msg)) await run(async () => { throw err; });
    }
  };
  const canEditSchedule = can("exams:update") && e.status !== "published";
  return (
    <div>
      <button className="btn-ghost mb-3" onClick={onBack}>← All exams</button>
      <div className="card mb-4 flex flex-wrap items-center justify-between gap-3">
        <div><h2 className="font-display text-xl text-brand-900">{e.name}</h2><p className="text-sm text-ink-soft">{e.start_date ? `${fmtDate(e.start_date)} – ${fmtDate(e.end_date)}` : "Dates not set"}</p></div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={tone(e.status)}>{e.status}</Badge>
          <span className="text-xs text-ink-faint">draft → scheduled → marks entry → published</span>
          {canEditSchedule && <button className="btn-ghost border border-black/10" onClick={() => setEditSubjects(true)}>Edit subjects</button>}
          {can("exams:update") && (e.status === "scheduled" || e.status === "ongoing") && <button className="btn-primary" onClick={() => act(() => api.post<Exam>(`/exams/${exam.id}/open-marks-entry`), "Marks entry opened")}>Open marks entry</button>}
          {can("exams:publish") && e.status === "marks_entry" && <button className="btn-primary" onClick={publish}>Publish results</button>}
          {can("exams:unlock") && e.status === "published" && <button className="btn-ghost border border-black/10" onClick={() => setUnlock(true)}>Unlock</button>}
        </div>
      </div>
      <Tabs tabs={[{ id: "schedule", label: "Schedule" }, { id: "marks", label: "Marks entry" }, { id: "results", label: "Results" }]} value={tab} onChange={setTab} />
      {tab === "schedule" && <Loading q={sched}>{(s) => <div className="card"><DataTable rows={s.subjects} rowKey={(r) => r.id} empty="No subjects yet. Use Edit subjects to build the schedule." columns={[
        { header: "Subject", cell: (r) => r.subject }, { header: "Date", cell: (r) => fmtDate(r.exam_date) }, { header: "Time", cell: (r) => (r.start_time ? `${hhmm(r.start_time)}–${hhmm(r.end_time)}` : "–") }, { header: "Max", cell: (r) => r.max_marks }, { header: "Pass", cell: (r) => r.pass_marks ?? "–" }]} /></div>}</Loading>}
      {tab === "marks" && <Loading q={sched}>{(s) => <MarksTab exam={e} subjects={s.subjects} />}</Loading>}
      {tab === "results" && <ResultsTab exam={e} />}
      {editSubjects && <SubjectsModal exam={e} current={sched.data?.subjects ?? []} onClose={() => setEditSubjects(false)} onDone={() => { setEditSubjects(false); refresh(); onChange({ ...e, status: e.status === "draft" ? "scheduled" : e.status }); }} />}
      {unlock && <UnlockModal onClose={() => setUnlock(false)} onDone={(x) => { setUnlock(false); refresh(); onChange(x); }} id={exam.id} />}
    </div>
  );
}

function UnlockModal({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: (e: Exam) => void }) {
  const run = useAction();
  const [reason, setReason] = useState("");
  return (
    <Modal open title="Unlock published exam" onClose={onClose}>
      <form className="space-y-3" onSubmit={async (ev) => { ev.preventDefault(); let out: Exam | null = null; if (await run(async () => { out = (await api.post<Exam>(`/exams/${id}/unlock`, { reason })).data; }, "Exam unlocked for marks entry") && out) onDone(out); }}>
        <p className="text-sm text-ink-soft">The exam returns to marks entry and results are hidden from parents until it is published again.</p>
        <TextInput label="Reason" value={reason} onChange={setReason} required />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={reason.trim().length < 3}>Unlock</button></div>
      </form>
    </Modal>
  );
}

interface Row { subject_id: string; selected: boolean; exam_date: string; start_time: string; end_time: string; max_marks: string; pass_marks: string }
function SubjectsModal({ exam, current, onClose, onDone }: { exam: Exam; current: ExamSubject[]; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const gs = useGet<{ items: { subject_id: string; name: string; max_marks: number | null }[] }>(["grade-subjects", exam.grade_id], `/grades/${exam.grade_id}/subjects`);
  const [rows, setRows] = useState<Record<string, Row>>({});
  useEffect(() => {
    if (!gs.data) return;
    const m: Record<string, Row> = {};
    gs.data.items.forEach((g) => {
      const c = current.find((x) => x.subject_id === g.subject_id);
      m[g.subject_id] = { subject_id: g.subject_id, selected: !!c, exam_date: c?.exam_date ?? "", start_time: hhmm(c?.start_time), end_time: hhmm(c?.end_time), max_marks: String(c?.max_marks ?? g.max_marks ?? 100), pass_marks: c?.pass_marks == null ? "" : String(c.pass_marks) };
    });
    setRows(m);
  }, [gs.data, current]);
  const upd = (id: string, k: keyof Row, v: string | boolean) => setRows((s) => ({ ...s, [id]: { ...s[id], [k]: v } }));
  const chosen = Object.values(rows).filter((r) => r.selected);
  return (
    <Modal open wide title="Exam subjects" onClose={onClose}>
      <Loading q={gs}>{(g) => (
        <div className="space-y-3">
          <div className="overflow-x-auto"><table className="w-full"><thead><tr><th className="th" /><th className="th">Subject</th><th className="th">Date</th><th className="th">Start</th><th className="th">End</th><th className="th">Max</th><th className="th">Pass</th></tr></thead>
            <tbody>{g.items.map((s) => { const r = rows[s.subject_id]; if (!r) return null; return (
              <tr key={s.subject_id} className="border-t border-black/5">
                <td className="td"><input type="checkbox" checked={r.selected} onChange={(e) => upd(s.subject_id, "selected", e.target.checked)} /></td><td className="td">{s.name}</td>
                <td className="td"><input type="date" className="input !py-1" disabled={!r.selected} value={r.exam_date} min={exam.start_date ?? undefined} max={exam.end_date ?? undefined} onChange={(e) => upd(s.subject_id, "exam_date", e.target.value)} /></td>
                <td className="td"><input type="time" className="input !py-1" disabled={!r.selected} value={r.start_time} onChange={(e) => upd(s.subject_id, "start_time", e.target.value)} /></td>
                <td className="td"><input type="time" className="input !py-1" disabled={!r.selected} value={r.end_time} onChange={(e) => upd(s.subject_id, "end_time", e.target.value)} /></td>
                <td className="td w-20"><input type="number" className="input !py-1" disabled={!r.selected} value={r.max_marks} onChange={(e) => upd(s.subject_id, "max_marks", e.target.value)} /></td>
                <td className="td w-20"><input type="number" className="input !py-1" disabled={!r.selected} value={r.pass_marks} onChange={(e) => upd(s.subject_id, "pass_marks", e.target.value)} /></td>
              </tr>); })}</tbody></table></div>
          <div className="flex justify-end gap-2"><button className="btn-ghost" onClick={onClose}>Cancel</button>
            <button className="btn-primary" disabled={chosen.length === 0} onClick={async () => {
              const items = chosen.map((r) => ({ subject_id: r.subject_id, exam_date: r.exam_date || null, start_time: r.start_time || null, end_time: r.end_time || null, max_marks: Number(r.max_marks), pass_marks: r.pass_marks === "" ? null : Number(r.pass_marks) }));
              if (await run(() => api.put(`/exams/${exam.id}/subjects`, { items }), "Subjects saved")) onDone();
            }}>Save subjects</button></div>
        </div>)}</Loading>
    </Modal>
  );
}

/* ---------- marks ---------- */
interface MarkRow { enrollment_id: string; roll_number: number | null; name: string; marks_obtained: number | null; is_absent: boolean; grade_code: string | null; remark: string | null }
interface Sheet { exam_status: string; max_marks: number; pass_marks: number | null; editable: boolean; items: MarkRow[] }

function MarksTab({ exam, subjects }: { exam: Exam; subjects: ExamSubject[] }) {
  const { can, persona } = useAuth();
  const { rows, classes } = useSectionOptions();
  const [esId, setEsId] = useState("");
  const [section, setSection] = useState("");
  const es = subjects.find((s) => s.id === esId);
  const sectionOpts = useMemo(() => {
    if (persona === "admin") return rows.filter((r) => r.grade_id === exam.grade_id).map((r) => ({ value: r.id, label: `${r.grade} ${r.name}` }));
    const seen = new Map<string, string>();
    classes.filter((c) => c.grade_id === exam.grade_id && (!es || c.subject_id === es.subject_id || c.is_coordinator)).forEach((c) => seen.set(c.section_id, `${c.grade} ${c.section}`));
    return [...seen].map(([value, label]) => ({ value, label }));
  }, [persona, rows, classes, exam.grade_id, es]);
  useEffect(() => { setSection(""); }, [esId]);
  if (!can("marks:read")) return <Empty>You do not have access to marks.</Empty>;
  if (subjects.length === 0) return <Empty>Add subjects to the exam first.</Empty>;
  return (
    <div>
      <Toolbar>
        <Pick label="Subject" value={esId} onChange={setEsId} options={subjects.map((s) => ({ value: s.id, label: s.subject }))} />
        <Pick label="Section" value={section} onChange={setSection} options={sectionOpts} />
      </Toolbar>
      {esId && section ? <MarksGrid key={`${esId}${section}${exam.status}`} exam={exam} esId={esId} section={section} /> : <Empty>Select a subject and section. Teachers see the sections where they teach the subject.</Empty>}
    </div>
  );
}

function MarksGrid({ exam, esId, section }: { exam: Exam; esId: string; section: string }) {
  const { can } = useAuth();
  const run = useAction();
  const q = useGet<Sheet>(["marks-sheet"], `/exams/${exam.id}/subjects/${esId}/marks`, { section_id: section });
  const [edits, setEdits] = useState<Record<string, Partial<MarkRow>>>({});
  const upd = (id: string, p: Partial<MarkRow>) => setEdits((s) => ({ ...s, [id]: { ...s[id], ...p } }));
  return (
    <Loading q={q}>{(sh) => {
      const editable = sh.editable && can("marks:enter");
      const val = (r: MarkRow) => ({ ...r, ...edits[r.enrollment_id] });
      const over = sh.items.some((r) => { const m = val(r).marks_obtained; return m != null && Number(m) > Number(sh.max_marks); });
      return (
        <div className="card">
          <p className="mb-3 text-sm text-ink-soft">Out of {sh.max_marks}{sh.pass_marks != null ? ` · pass ${sh.pass_marks}` : ""}. {editable ? "" : sh.exam_status === "published" ? "Results are published and locked." : "Marks entry is not open for this exam."}</p>
          <div className="overflow-x-auto"><table className="w-full"><thead><tr><th className="th">Roll</th><th className="th">Student</th><th className="th">Marks</th><th className="th">Absent</th><th className="th">Grade</th><th className="th">Remark</th></tr></thead>
            <tbody>{sh.items.map((r) => { const v = val(r); const bad = v.marks_obtained != null && Number(v.marks_obtained) > Number(sh.max_marks); return (
              <tr key={r.enrollment_id} className="border-t border-black/5">
                <td className="td">{r.roll_number ?? ""}</td><td className="td">{r.name}</td>
                <td className="td w-28"><input type="number" min={0} max={sh.max_marks} step="0.5" className={`input !py-1 ${bad ? "!border-red-500" : ""}`} disabled={!editable || v.is_absent} value={v.is_absent ? "" : v.marks_obtained ?? ""} onChange={(e) => upd(r.enrollment_id, { marks_obtained: e.target.value === "" ? null : Number(e.target.value) })} /></td>
                <td className="td"><input type="checkbox" disabled={!editable} checked={v.is_absent} onChange={(e) => upd(r.enrollment_id, { is_absent: e.target.checked, marks_obtained: null })} /></td>
                <td className="td">{r.grade_code ?? "–"}</td>
                <td className="td"><input className="input !py-1" disabled={!editable} maxLength={500} value={v.remark ?? ""} onChange={(e) => upd(r.enrollment_id, { remark: e.target.value })} /></td>
              </tr>); })}</tbody></table></div>
          {editable && <div className="mt-4 flex items-center justify-end gap-3">
            {over && <span className="text-sm text-red-700">Some marks exceed {sh.max_marks}</span>}
            <button className="btn-primary" disabled={over || Object.keys(edits).length === 0} onClick={async () => {
              const items = Object.keys(edits).map((id) => { const v = val(sh.items.find((x) => x.enrollment_id === id)!); return { enrollment_id: id, marks_obtained: v.is_absent ? null : v.marks_obtained, is_absent: v.is_absent, remark: v.remark || null }; });
              if (await run(() => api.put(`/exams/${exam.id}/subjects/${esId}/marks`, { items }), "Marks saved")) { setEdits({}); q.refetch(); }
            }}>Save marks</button></div>}
        </div>);
    }}</Loading>
  );
}

/* ---------- results ---------- */
interface Result { items: { enrollment_id: string; roll_number: number | null; name: string; subjects: { subject_id: string; subject: string; marks_obtained: number | null; is_absent: boolean; max_marks: number }[]; total: number; max_total: number; percentage: number; grade: string | null; result: string; rank: number }[] }
function ResultsTab({ exam }: { exam: Exam }) {
  const { rows, classes, options } = useSectionOptions();
  const [section, setSection] = useState("");
  void rows; void classes;
  const q = useGet<Result>(["exam-results", exam.id], `/exams/${exam.id}/results`, { section_id: section }, !!section);
  const sectionOpts = options.filter((o) => {
    const r = rows.find((x) => x.id === o.value); if (r) return r.grade_id === exam.grade_id;
    const c = classes.find((x) => x.section_id === o.value); return c ? c.grade_id === exam.grade_id : true;
  });
  return (
    <div>
      <Toolbar><Pick label="Section" value={section} onChange={setSection} options={sectionOpts} /></Toolbar>
      {exam.status !== "published" && <p className="mb-3 text-sm text-ink-soft">Results are not published yet; coordinators and administrators see provisional figures.</p>}
      {section && <Loading q={q}>{(d) => (
        <div className="card overflow-x-auto">
          {d.items.length === 0 ? <Empty>No students.</Empty> : (
            <table className="w-full"><thead><tr><th className="th">Rank</th><th className="th">Student</th>{d.items[0].subjects.map((s) => <th key={s.subject_id} className="th">{s.subject}</th>)}<th className="th">Total</th><th className="th">%</th><th className="th">Grade</th><th className="th">Result</th></tr></thead>
              <tbody>{[...d.items].sort((a, b) => a.rank - b.rank).map((r) => (
                <tr key={r.enrollment_id} className="border-t border-black/5"><td className="td font-medium">{r.rank}</td><td className="td whitespace-nowrap">{r.name}</td>
                  {r.subjects.map((s) => <td key={s.subject_id} className="td">{s.is_absent ? "AB" : s.marks_obtained ?? "–"}</td>)}
                  <td className="td">{r.total}/{r.max_total}</td><td className="td">{r.percentage}</td><td className="td">{r.grade ?? "–"}</td><td className="td"><Badge tone={r.result === "pass" ? "good" : "bad"}>{r.result}</Badge></td></tr>))}</tbody></table>)}
        </div>)}</Loading>}
    </div>
  );
}
