import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, DataTable, Loading, Modal, Pager, SelectInput, Tabs, TextInput, useAction, useGet, usePaged, fmtDate, opts } from "@/components/kit";
import { Empty, PageHeader, Section } from "@/components/ui";
import { ChildPicker, Pick, Toolbar, useChild, useGrades } from "../attendance/shared";
import ExamDetail from "./ExamDetail";

export interface Exam { id: string; exam_type_id: number; grade_id: number; name: string; start_date: string | null; end_date: string | null; grading_scheme_id: number; status: string; published_at: string | null }
export interface ExamType { id: number; name: string; weightage: number | null; sort_order: number }
export interface Scheme { id: number; name: string; is_default: boolean; bands: Band[] }
interface Band { grade_code: string; min_percent: number; max_percent: number; grade_point: number | null; description: string | null }

export default function ExamsPage() {
  const { persona, can } = useAuth();
  const [tab, setTab] = useState("exams");
  const [open, setOpen] = useState<Exam | null>(null);
  if (persona === "parent") return <div><PageHeader title="Exam results" subtitle="Published results for your child" /><ParentResults /></div>;
  const tabs = [{ id: "exams", label: "Exams" }, ...(can("exams:manage") ? [{ id: "types", label: "Exam types" }] : []), ...(can("grading:manage") ? [{ id: "schemes", label: "Grading schemes" }] : [])];
  return (
    <div>
      <PageHeader title="Exams" subtitle="Schedule exams, enter marks and publish results" />
      {open ? <ExamDetail exam={open} onBack={() => setOpen(null)} onChange={setOpen} /> : (
        <>
          <Tabs tabs={tabs} value={tab} onChange={setTab} />
          {tab === "exams" && <ExamList onOpen={setOpen} />}
          {tab === "types" && <ExamTypes />}
          {tab === "schemes" && <Schemes />}
        </>
      )}
    </div>
  );
}

const statusTone = (s: string) => (s === "published" ? "good" : s === "draft" ? "neutral" : "warn") as "good" | "warn" | "neutral";

function ExamList({ onOpen }: { onOpen: (e: Exam) => void }) {
  const { can } = useAuth();
  const grades = useGrades();
  const types = useGet<{ items: ExamType[] }>(["exam-types"], "/exam-types");
  const [grade, setGrade] = useState("");
  const [status, setStatus] = useState("");
  const list = usePaged<Exam>("exams", "/exams", { grade_id: grade, status });
  const [create, setCreate] = useState(false);
  const qc = useQueryClient();
  return (
    <div>
      <Toolbar>
        <Pick label="Grade" value={grade} onChange={(v) => { setGrade(v); list.setPage(1); }} options={grades.options} placeholder="All grades" />
        <Pick label="Status" value={status} onChange={(v) => { setStatus(v); list.setPage(1); }} options={["draft", "scheduled", "marks_entry", "published"].map((v) => ({ value: v, label: v.replace("_", " ") }))} placeholder="All" />
        {can("exams:create") && <div className="ml-auto !min-w-0"><button className="btn-primary" onClick={() => setCreate(true)}>New exam</button></div>}
      </Toolbar>
      <Loading q={list}>{(d) => (
        <div className="card">
          <DataTable rows={d.items} rowKey={(r) => r.id} onRowClick={onOpen} empty="No exams yet." columns={[
            { header: "Exam", cell: (r) => <span className="font-medium">{r.name}</span> },
            { header: "Type", cell: (r) => types.data?.items.find((t) => t.id === r.exam_type_id)?.name ?? "" },
            { header: "Grade", cell: (r) => grades.options.find((g) => g.value === String(r.grade_id))?.label ?? "" },
            { header: "Dates", cell: (r) => (r.start_date ? `${fmtDate(r.start_date)} – ${fmtDate(r.end_date)}` : "–") },
            { header: "Status", cell: (r) => <Badge tone={statusTone(r.status)}>{r.status}</Badge> }]} />
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
        </div>)}</Loading>
      {create && <CreateExam types={types.data?.items ?? []} onClose={() => setCreate(false)} onDone={(e) => { setCreate(false); qc.invalidateQueries({ queryKey: ["exams"] }); onOpen(e); }} />}
    </div>
  );
}

function CreateExam({ types, onClose, onDone }: { types: ExamType[]; onClose: () => void; onDone: (e: Exam) => void }) {
  const run = useAction();
  const grades = useGrades();
  const schemes = useGet<{ items: Scheme[] }>(["schemes"], "/grading-schemes");
  const [f, setF] = useState({ name: "", exam_type_id: "", grade_id: "", start_date: "", end_date: "", grading_scheme_id: "" });
  const set = (k: keyof typeof f) => (v: string) => setF((s) => ({ ...s, [k]: v }));
  return (
    <Modal open title="New exam" onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        let created: Exam | null = null;
        const ok = await run(async () => { created = (await api.post<Exam>("/exams", { name: f.name, exam_type_id: Number(f.exam_type_id), grade_id: Number(f.grade_id), start_date: f.start_date || null, end_date: f.end_date || null, grading_scheme_id: f.grading_scheme_id ? Number(f.grading_scheme_id) : null })).data; }, "Exam created");
        if (ok && created) onDone(created);
      }}>
        <TextInput label="Name" value={f.name} onChange={set("name")} required placeholder="Term 1 Examination" />
        <div className="grid grid-cols-2 gap-3"><SelectInput label="Exam type" value={f.exam_type_id} onChange={set("exam_type_id")} options={opts(types, (t) => String(t.id), (t) => t.name)} required /><SelectInput label="Grade" value={f.grade_id} onChange={set("grade_id")} options={grades.options} required /></div>
        <div className="grid grid-cols-2 gap-3"><TextInput label="Starts" type="date" value={f.start_date} onChange={set("start_date")} /><TextInput label="Ends" type="date" value={f.end_date} onChange={set("end_date")} /></div>
        <SelectInput label="Grading scheme" value={f.grading_scheme_id} onChange={set("grading_scheme_id")} placeholder="School default" options={opts(schemes.data?.items, (s) => String(s.id), (s) => s.name)} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Create</button></div>
      </form>
    </Modal>
  );
}

function ExamTypes() {
  const q = useGet<{ items: ExamType[] }>(["exam-types"], "/exam-types");
  const [edit, setEdit] = useState<Partial<ExamType> | null>(null);
  const qc = useQueryClient();
  return (
    <div>
      <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setEdit({ sort_order: 0 })}>Add exam type</button></div>
      <Loading q={q}>{(d) => <div className="card"><DataTable rows={d.items} rowKey={(r) => String(r.id)} onRowClick={setEdit} empty="No exam types." columns={[{ header: "Name", cell: (r) => r.name }, { header: "Weightage %", cell: (r) => r.weightage ?? "–" }, { header: "Order", cell: (r) => r.sort_order }]} /></div>}</Loading>
      {edit && <TypeModal t={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); qc.invalidateQueries({ queryKey: ["exam-types"] }); }} />}
    </div>
  );
}
function TypeModal({ t, onClose, onDone }: { t: Partial<ExamType>; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [f, setF] = useState({ name: t.name ?? "", weightage: t.weightage == null ? "" : String(t.weightage), sort_order: String(t.sort_order ?? 0) });
  return (
    <Modal open title={t.id ? "Edit exam type" : "Add exam type"} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); const body = { name: f.name, weightage: f.weightage === "" ? null : Number(f.weightage), sort_order: Number(f.sort_order) }; if (await run(() => (t.id ? api.patch(`/exam-types/${t.id}`, body) : api.post("/exam-types", body)), "Exam type saved")) onDone(); }}>
        <TextInput label="Name" value={f.name} onChange={(v) => setF({ ...f, name: v })} required />
        <div className="grid grid-cols-2 gap-3"><TextInput label="Weightage (%)" type="number" value={f.weightage} onChange={(v) => setF({ ...f, weightage: v })} /><TextInput label="Sort order" type="number" value={f.sort_order} onChange={(v) => setF({ ...f, sort_order: v })} /></div>
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Save</button></div>
      </form>
    </Modal>
  );
}

function Schemes() {
  const q = useGet<{ items: Scheme[] }>(["schemes"], "/grading-schemes");
  const [edit, setEdit] = useState<Scheme | "new" | null>(null);
  const qc = useQueryClient();
  return (
    <div>
      <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setEdit("new")}>Add scheme</button></div>
      <Loading q={q}>{(d) => d.items.length === 0 ? <Empty>No grading schemes.</Empty> : (
        <div className="grid gap-4 md:grid-cols-2">{d.items.map((s) => (
          <Section key={s.id} title={s.name} action={<div className="flex items-center gap-2">{s.is_default && <Badge tone="good">default</Badge>}<button className="btn-ghost !py-1" onClick={() => setEdit(s)}>Edit</button></div>}>
            <table className="w-full"><thead><tr><th className="th">Grade</th><th className="th">Range</th><th className="th">Points</th><th className="th">Meaning</th></tr></thead>
              <tbody>{s.bands.map((b) => <tr key={b.grade_code} className="border-t border-black/5"><td className="td font-medium">{b.grade_code}</td><td className="td">{b.min_percent}–{b.max_percent}%</td><td className="td">{b.grade_point ?? "–"}</td><td className="td">{b.description ?? ""}</td></tr>)}</tbody></table>
          </Section>))}</div>)}</Loading>
      {edit && <SchemeModal s={edit === "new" ? null : edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); qc.invalidateQueries({ queryKey: ["schemes"] }); }} />}
    </div>
  );
}
function SchemeModal({ s, onClose, onDone }: { s: Scheme | null; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [name, setName] = useState(s?.name ?? "");
  const [isDefault, setDefault] = useState(s?.is_default ?? false);
  const [bands, setBands] = useState<{ grade_code: string; min_percent: string; max_percent: string; grade_point: string; description: string }[]>(
    (s?.bands ?? []).map((b) => ({ grade_code: b.grade_code, min_percent: String(b.min_percent), max_percent: String(b.max_percent), grade_point: b.grade_point == null ? "" : String(b.grade_point), description: b.description ?? "" })).reverse());
  const upd = (i: number, k: string, v: string) => setBands((b) => b.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  return (
    <Modal open wide title={s ? `Edit ${s.name}` : "Add grading scheme"} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        const body = { name, is_default: isDefault, bands: bands.map((b) => ({ grade_code: b.grade_code, min_percent: Number(b.min_percent), max_percent: Number(b.max_percent), grade_point: b.grade_point === "" ? null : Number(b.grade_point), description: b.description || null })) };
        if (await run(() => (s ? api.patch(`/grading-schemes/${s.id}`, body) : api.post("/grading-schemes", body)), "Grading scheme saved")) onDone();
      }}>
        <TextInput label="Name" value={name} onChange={setName} required />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={isDefault} onChange={(e) => setDefault(e.target.checked)} /> Use as the default scheme</label>
        <div className="space-y-2">
          <div className="grid grid-cols-[4rem_1fr_1fr_1fr_2fr_2rem] gap-2 text-xs font-medium uppercase text-ink-soft"><span>Grade</span><span>From %</span><span>To %</span><span>Points</span><span>Meaning</span><span /></div>
          {bands.map((b, i) => (
            <div key={i} className="grid grid-cols-[4rem_1fr_1fr_1fr_2fr_2rem] gap-2">
              <input className="input" value={b.grade_code} maxLength={5} required onChange={(e) => upd(i, "grade_code", e.target.value)} />
              <input className="input" type="number" step="0.01" required value={b.min_percent} onChange={(e) => upd(i, "min_percent", e.target.value)} />
              <input className="input" type="number" step="0.01" required value={b.max_percent} onChange={(e) => upd(i, "max_percent", e.target.value)} />
              <input className="input" type="number" step="0.1" value={b.grade_point} onChange={(e) => upd(i, "grade_point", e.target.value)} />
              <input className="input" value={b.description} onChange={(e) => upd(i, "description", e.target.value)} />
              <button type="button" className="btn-ghost !px-1" aria-label="Remove band" onClick={() => setBands((x) => x.filter((_, j) => j !== i))}>×</button>
            </div>))}
          <button type="button" className="btn-ghost border border-black/10" onClick={() => setBands((x) => [...x, { grade_code: "", min_percent: "", max_percent: "", grade_point: "", description: "" }])}>Add band</button>
          <p className="text-xs text-ink-faint">Bands must start at 0, reach 100 and not overlap (for example 0–39.99, 40–59.99 …). Schemes used by a published exam cannot have bands changed.</p>
        </div>
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={bands.length === 0}>Save</button></div>
      </form>
    </Modal>
  );
}

/* ---------- parent results ---------- */
interface ChildResult { exam: Exam; subjects: { subject_id: string; subject: string; max_marks: number; marks_obtained: number | null; is_absent: boolean; grade_code: string | null }[]; total: number; max_total: number; percentage: number; grade: string | null; result: string; rank: number }
function ParentResults() {
  const { children, id, setId } = useChild();
  const q = useGet<{ items: ChildResult[] }>(["child-results"], `/students/${id}/results`, {}, !!id);
  return (
    <div>
      <ChildPicker children={children} value={id} onChange={setId} />
      {id && <Loading q={q}>{(d) => d.items.length === 0 ? <Empty>No results have been published yet.</Empty> : (
        <div className="space-y-4">{d.items.map((r) => (
          <Section key={r.exam.id} title={r.exam.name} action={<div className="flex items-center gap-2 text-sm"><span>Rank {r.rank}</span><Badge tone={r.result === "pass" ? "good" : "bad"}>{r.result}</Badge></div>}>
            <DataTable rows={r.subjects} rowKey={(s) => s.subject_id} columns={[{ header: "Subject", cell: (s) => s.subject }, { header: "Marks", cell: (s) => (s.is_absent ? "Absent" : s.marks_obtained ?? "–") }, { header: "Out of", cell: (s) => s.max_marks }, { header: "Grade", cell: (s) => s.grade_code ?? "–" }]} />
            <p className="mt-3 text-sm font-medium">Total {r.total}/{r.max_total} · {r.percentage}% · Grade {r.grade ?? "–"}</p>
          </Section>))}</div>)}</Loading>}
    </div>
  );
}
