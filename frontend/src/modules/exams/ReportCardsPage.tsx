import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, Checkbox, DataTable, Loading, Modal, Pager, SelectInput, TextArea, TextInput, useAction, useGet, usePaged } from "@/components/kit";
import { Empty, PageHeader } from "@/components/ui";
import { ChildPicker, Pick, Toolbar, saveBlob, useChild, useSectionOptions } from "../attendance/shared";
import type { Exam } from "./ExamsPage";

interface RC { id: string; term_name: string; status: string; percentage: number | null; overall_grade: string | null; rank_in_section: number | null; result: string; student_id: string; name: string; roll_number: number | null; section_id: string; published_at: string | null }
interface Detail {
  id: string; term_name: string; status: string; total_marks: number | null; marks_obtained: number | null; percentage: number | null; overall_grade: string | null; rank_in_section: number | null;
  attendance_days_present: number | null; attendance_days_total: number | null; coordinator_remarks: string | null; principal_remarks: string | null; result: string;
  student: { name: string; admission_number: string; roll_number: number | null }; grade: string; section: string;
  subjects: { subject_id: string; subject: string; marks_obtained: number | null; max_marks: number | null; grade_code: string | null }[];
  co_scholastic: { area: string; grade_code: string | null; remark: string | null }[];
}
const AREAS = ["art", "music", "physical_education", "discipline", "work_habits", "social_skills"];
const areaLabel = (a: string) => a.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

async function downloadPdf(id: string, name: string, run: ReturnType<typeof useAction>) {
  await run(async () => { const r = await api.get<Blob>(`/report-cards/${id}/pdf`, { responseType: "blob" }); saveBlob(r.data, `report-card-${name.replace(/\s+/g, "_")}.pdf`); }, "PDF downloaded");
}

export default function ReportCardsPage() {
  const { persona } = useAuth();
  return (
    <div>
      <PageHeader title="Report cards" subtitle={persona === "parent" ? "Published report cards for your child" : "Generate, review, approve and publish report cards"} />
      {persona === "parent" ? <ParentCards /> : <StaffCards />}
    </div>
  );
}

function ParentCards() {
  const { children, id, setId } = useChild();
  const list = usePaged<RC>("rc-parent", "/report-cards", { student_id: id }, !!id);
  const [open, setOpen] = useState<RC | null>(null);
  const run = useAction();
  return (
    <div>
      <ChildPicker children={children} value={id} onChange={setId} />
      {id && <Loading q={list}>{(d) => <div className="card"><DataTable rows={d.items} rowKey={(r) => r.id} onRowClick={setOpen} empty="No report cards have been published yet." columns={[
        { header: "Term", cell: (r) => <span className="font-medium">{r.term_name}</span> }, { header: "Percentage", cell: (r) => (r.percentage == null ? "–" : `${r.percentage}%`) }, { header: "Grade", cell: (r) => r.overall_grade ?? "–" }, { header: "Result", cell: (r) => <span className="capitalize">{r.result}</span> },
        { header: "", cell: (r) => <button className="btn-ghost !py-1" onClick={(e) => { e.stopPropagation(); downloadPdf(r.id, `${r.name}-${r.term_name}`, run); }}>PDF</button> }]} />
        <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} /></div>}</Loading>}
      {open && <CardModal id={open.id} onClose={() => setOpen(null)} onChanged={() => undefined} />}
    </div>
  );
}

function StaffCards() {
  const { can } = useAuth();
  const { options, rows, classes } = useSectionOptions();
  const { me } = useAuth();
  const [section, setSection] = useState("");
  const [term, setTerm] = useState("");
  const [status, setStatus] = useState("");
  useEffect(() => { if (!section) { const cs = (me as unknown as { coordinator_section?: { section_id: string } } | null)?.coordinator_section; setSection(cs?.section_id ?? options[0]?.value ?? ""); } }, [options, me, section]);
  const list = usePaged<RC>("report-cards", "/report-cards", { section_id: section, term_name: term, status }, !!section);
  const [open, setOpen] = useState<RC | null>(null);
  const [gen, setGen] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["report-cards"] });
  const gradeId = rows.find((r) => r.id === section)?.grade_id ?? classes.find((c) => c.section_id === section)?.grade_id;
  const terms = useMemo(() => [...new Set((list.data?.items ?? []).map((r) => r.term_name))], [list.data]);
  return (
    <div>
      <Toolbar>
        <Pick label="Section" value={section} onChange={(v) => { setSection(v); list.setPage(1); }} options={options} />
        <TextInput label="Term" value={term} onChange={(v) => { setTerm(v); list.setPage(1); }} placeholder="e.g. Term 1" />
        <Pick label="Status" value={status} onChange={(v) => { setStatus(v); list.setPage(1); }} options={["draft", "approved", "published"].map((v) => ({ value: v, label: v }))} placeholder="All" />
        <div className="ml-auto flex gap-2 !min-w-0">
          {can("report_cards:generate") && <button className="btn-primary" disabled={!section} onClick={() => setGen(true)}>Generate</button>}
          {can("report_cards:publish") && <button className="btn-ghost border border-black/10" disabled={!section || !term} title={term ? "" : "Enter the term to publish"} onClick={async () => { if (confirm(`Publish all approved ${term} report cards for this section to parents?`)) { let msg = ""; if (await run(async () => { const r = await api.post<{ published: number; still_draft: number }>("/report-cards/publish", { section_id: section, term_name: term }); msg = `${r.data.published} published, ${r.data.still_draft} still draft`; }, "Published")) { refresh(); void msg; } } }}>Publish approved</button>}
        </div>
      </Toolbar>
      {terms.length > 0 && !term && <p className="mb-3 text-xs text-ink-faint">Terms here: {terms.join(", ")}. Enter a term above to publish.</p>}
      {!section ? <Empty>No sections available.</Empty> : <Loading q={list}>{(d) => (
        <div className="card"><DataTable rows={d.items} rowKey={(r) => r.id} onRowClick={setOpen} empty="No report cards. Use Generate once exams are published." columns={[
          { header: "Roll", cell: (r) => r.roll_number ?? "" }, { header: "Student", cell: (r) => <span className="font-medium">{r.name}</span> }, { header: "Term", cell: (r) => r.term_name },
          { header: "%", cell: (r) => r.percentage ?? "–" }, { header: "Grade", cell: (r) => r.overall_grade ?? "–" }, { header: "Rank", cell: (r) => r.rank_in_section ?? "–" }, { header: "Status", cell: (r) => <Badge>{r.status}</Badge> }]} />
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} /></div>)}</Loading>}
      {gen && <GenerateModal section={section} gradeId={gradeId} onClose={() => setGen(false)} onDone={(t) => { setGen(false); setTerm(t); refresh(); }} />}
      {open && <CardModal id={open.id} onClose={() => setOpen(null)} onChanged={refresh} />}
    </div>
  );
}

function GenerateModal({ section, gradeId, onClose, onDone }: { section: string; gradeId?: number; onClose: () => void; onDone: (term: string) => void }) {
  const run = useAction();
  const exams = useGet<{ items: Exam[] }>(["published-exams", gradeId], "/exams", { grade_id: gradeId, status: "published", page_size: 100 }, gradeId != null);
  const [term, setTerm] = useState("");
  const [sel, setSel] = useState<string[]>([]);
  return (
    <Modal open title="Generate report cards" onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        let n = 0;
        if (await run(async () => { n = (await api.post<{ generated: number }>("/report-cards/generate", { section_id: section, term_name: term, exam_ids: sel.length ? sel : null })).data.generated; }, "Report cards generated")) { void n; onDone(term); }
      }}>
        <TextInput label="Term name" value={term} onChange={setTerm} required placeholder="Term 1" hint="Regenerating the same term resets draft cards." />
        <div><label className="label">Published exams to include</label>
          {exams.isLoading ? <p className="text-sm text-ink-soft">Loading…</p> : (exams.data?.items ?? []).length === 0 ? <p className="text-sm text-ink-soft">No published exams for this grade yet.</p> : (
            <div className="space-y-1">{exams.data!.items.map((x) => <Checkbox key={x.id} label={x.name} checked={sel.includes(x.id)} onChange={(c) => setSel((s) => (c ? [...s, x.id] : s.filter((i) => i !== x.id)))} />)}<p className="text-xs text-ink-faint">Leave all unticked to include every published exam.</p></div>)}
        </div>
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Generate</button></div>
      </form>
    </Modal>
  );
}

function CardModal({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { can, persona } = useAuth();
  const run = useAction();
  const q = useGet<Detail>(["rc-detail", id], `/report-cards/${id}`);
  const [cr, setCr] = useState("");
  const [pr, setPr] = useState("");
  const [result, setResult] = useState("pending");
  const [co, setCo] = useState<Record<string, { grade_code: string; remark: string }>>({});
  useEffect(() => {
    if (!q.data) return;
    setCr(q.data.coordinator_remarks ?? ""); setPr(q.data.principal_remarks ?? ""); setResult(q.data.result);
    setCo(Object.fromEntries(AREAS.map((a) => { const c = q.data!.co_scholastic.find((x) => x.area === a); return [a, { grade_code: c?.grade_code ?? "", remark: c?.remark ?? "" }]; })));
  }, [q.data]);
  const after = () => { q.refetch(); onChanged(); };
  return (
    <Modal open wide title="Report card" onClose={onClose}>
      <Loading q={q}>{(d) => {
        const editable = persona !== "parent" && d.status !== "published";
        const canRemark = editable && can("report_cards:update");
        const principal = editable && can("report_cards:approve");
        return (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div><div className="text-base font-semibold">{d.student.name}</div><div className="text-ink-soft">{d.grade} {d.section} · Adm. {d.student.admission_number} · {d.term_name}</div></div>
              <div className="flex items-center gap-2"><Badge>{d.status}</Badge><button className="btn-ghost border border-black/10" onClick={() => downloadPdf(d.id, `${d.student.name}-${d.term_name}`, run)}>Download PDF</button></div>
            </div>
            <DataTable rows={d.subjects} rowKey={(s) => s.subject_id} columns={[{ header: "Subject", cell: (s) => s.subject }, { header: "Marks", cell: (s) => s.marks_obtained ?? "–" }, { header: "Out of", cell: (s) => s.max_marks ?? "–" }, { header: "Grade", cell: (s) => s.grade_code ?? "–" }]} />
            <p className="font-medium">Total {d.marks_obtained}/{d.total_marks} · {d.percentage}% · Grade {d.overall_grade ?? "–"} · Rank {d.rank_in_section ?? "–"} · Attendance {d.attendance_days_present}/{d.attendance_days_total} days</p>
            <div>
              <h3 className="mb-2 text-sm font-semibold">Co-scholastic areas</h3>
              <div className="space-y-2">{AREAS.map((a) => (
                <div key={a} className="grid grid-cols-[9rem_5rem_1fr] items-center gap-2"><span>{areaLabel(a)}</span>
                  <input className="input !py-1" maxLength={10} placeholder="Grade" disabled={!canRemark} value={co[a]?.grade_code ?? ""} onChange={(e) => setCo((s) => ({ ...s, [a]: { ...s[a], grade_code: e.target.value } }))} />
                  <input className="input !py-1" placeholder="Remark" disabled={!canRemark} value={co[a]?.remark ?? ""} onChange={(e) => setCo((s) => ({ ...s, [a]: { ...s[a], remark: e.target.value } }))} /></div>))}</div>
              {canRemark && <button className="btn-ghost mt-2 border border-black/10" onClick={async () => { if (await run(() => api.put(`/report-cards/${id}/co-scholastic`, { items: AREAS.filter((a) => co[a]?.grade_code || co[a]?.remark).map((a) => ({ area: a, grade_code: co[a].grade_code || null, remark: co[a].remark || null })) }), "Co-scholastic saved")) after(); }}>Save co-scholastic</button>}
            </div>
            {canRemark ? <TextArea label="Class teacher remarks" value={cr} onChange={setCr} /> : d.coordinator_remarks && <p><b>Class teacher:</b> {d.coordinator_remarks}</p>}
            {principal ? <>
              <TextArea label="Principal remarks" value={pr} onChange={setPr} />
              <SelectInput label="Result" value={result} onChange={setResult} options={["pending", "promoted", "retained"].map((v) => ({ value: v, label: v }))} />
            </> : <>{d.principal_remarks && <p><b>Principal:</b> {d.principal_remarks}</p>}<p><b>Result:</b> <span className="capitalize">{d.result}</span></p></>}
            {editable && <div className="flex flex-wrap justify-end gap-2">
              {canRemark && <button className="btn-primary" onClick={async () => {
                const body: Record<string, string> = { coordinator_remarks: cr };
                if (principal) { body.principal_remarks = pr; body.result = result; }
                if (await run(() => api.patch(`/report-cards/${id}`, body), "Remarks saved")) after();
              }}>Save remarks</button>}
              {can("report_cards:approve") && d.status === "draft" && <button className="btn-primary" onClick={async () => { if (await run(() => api.post(`/report-cards/${id}/approve`), "Report card approved")) after(); }}>Approve</button>}
            </div>}
            {editable && can("report_cards:approve") && d.status === "draft" && <p className="text-xs text-ink-faint">Save the class teacher's remarks before approving; saving edits to an approved card returns it to draft.</p>}
          </div>);
      }}</Loading>
    </Modal>
  );
}
