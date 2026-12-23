import { useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, Checkbox, DataTable, Loading, Modal, Pager, SelectInput, Tabs, TextArea, TextInput, useAction, useGet, usePaged, fmtDate, today, opts } from "@/components/kit";
import { Empty, ErrorBox, PageHeader } from "@/components/ui";
import { ChildPicker, Pick, Toolbar, openProtectedFile, uploadFile, useChild, useChildSection, useGrades, useSectionOptions, useSubjects, type Opt } from "../attendance/shared";

interface Assignment { id: string; section_id: string; subject_id: string; teacher_id: string; title: string; description: string | null; assigned_date: string; due_date: string; max_marks: number | null; attachment_url: string | null; status: string }
interface Material { id: string; grade_id: number; section_id: string | null; subject_id: string; title: string; description: string | null; material_type: string; file_url: string | null; external_url: string | null; is_published: boolean; uploaded_by: string }

export default function AssignmentsPage() {
  const { persona, can } = useAuth();
  const [tab, setTab] = useState("assignments");
  return (
    <div>
      <PageHeader title="Homework and materials" subtitle={persona === "parent" ? "Homework set for your child and study resources" : "Set homework, record submissions and share study materials"} />
      <Tabs tabs={[{ id: "assignments", label: "Assignments" }, ...(can("materials:read") ? [{ id: "materials", label: "Study materials" }] : [])]} value={tab} onChange={setTab} />
      {tab === "assignments" ? (persona === "parent" ? <ParentAssignments /> : <StaffAssignments />) : <Materials />}
    </div>
  );
}

/* ---------- shared lookups ---------- */
function useSubjectNames() {
  const s = useSubjects();
  return (id: string) => s.options.find((o) => o.value === id)?.label ?? "";
}
function useSectionNames() {
  const { options } = useSectionOptions();
  return (id: string) => options.find((o) => o.value === id)?.label ?? "";
}

/* ---------- staff ---------- */
function StaffAssignments() {
  const { can, persona } = useAuth();
  const { options } = useSectionOptions();
  const [section, setSection] = useState("");
  const [status, setStatus] = useState("");
  const list = usePaged<Assignment>("assignments", "/assignments", { section_id: section, status });
  const [create, setCreate] = useState(false);
  const [open, setOpen] = useState<Assignment | null>(null);
  const subj = useSubjectNames();
  const sec = useSectionNames();
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["assignments"] });
  return (
    <div>
      <Toolbar>
        <Pick label="Section" value={section} onChange={(v) => { setSection(v); list.setPage(1); }} options={options} placeholder="All sections" />
        <Pick label="Status" value={status} onChange={(v) => { setStatus(v); list.setPage(1); }} options={["draft", "published", "closed"].map((v) => ({ value: v, label: v }))} placeholder="All" />
        {can("assignments:create") && persona === "teacher" && <div className="ml-auto !min-w-0"><button className="btn-primary" onClick={() => setCreate(true)}>New assignment</button></div>}
      </Toolbar>
      <Loading q={list}>{(d) => (
        <div className="card">
          <DataTable rows={d.items} rowKey={(r) => r.id} onRowClick={setOpen} empty="No assignments yet." columns={[
            { header: "Title", cell: (r) => <span className="font-medium">{r.title}</span> }, { header: "Class", cell: (r) => sec(r.section_id) }, { header: "Subject", cell: (r) => subj(r.subject_id) },
            { header: "Due", cell: (r) => fmtDate(r.due_date) }, { header: "Marks", cell: (r) => r.max_marks ?? "–" }, { header: "Status", cell: (r) => <Badge tone={r.status === "published" ? "good" : r.status === "closed" ? "neutral" : "warn"}>{r.status}</Badge> }]} />
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
        </div>)}</Loading>
      {create && <CreateAssignment onClose={() => setCreate(false)} onDone={() => { setCreate(false); refresh(); }} />}
      {open && <AssignmentDetail a={open} onClose={() => setOpen(null)} onChanged={refresh} />}
    </div>
  );
}

function CreateAssignment({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { classes } = useSectionOptions();
  const run = useAction();
  const pairs = classes.filter((c) => c.subject_id);
  const [pair, setPair] = useState("");
  const [f, setF] = useState({ title: "", description: "", due_date: today(), max_marks: "", publish: true });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const pairOpts: Opt[] = pairs.map((c) => ({ value: `${c.section_id}|${c.subject_id}`, label: `${c.grade} ${c.section}: ${c.subject}` }));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const [section_id, subject_id] = pair.split("|");
    setBusy(true);
    const ok = await run(async () => {
      const attachment_url = file ? await uploadFile(file) : null;
      await api.post("/assignments", { section_id, subject_id, title: f.title, description: f.description || null, due_date: f.due_date, max_marks: f.max_marks ? Number(f.max_marks) : null, attachment_url, publish: f.publish });
    }, f.publish ? "Assignment published" : "Draft saved");
    setBusy(false);
    if (ok) onDone();
  };
  return (
    <Modal open title="New assignment" onClose={onClose}>
      <form className="space-y-3" onSubmit={submit}>
        <SelectInput label="Class and subject" value={pair} onChange={setPair} options={pairOpts} required />
        <TextInput label="Title" value={f.title} onChange={(v) => setF({ ...f, title: v })} required />
        <TextArea label="Instructions" value={f.description} onChange={(v) => setF({ ...f, description: v })} />
        <div className="grid grid-cols-2 gap-3"><TextInput label="Due date" type="date" value={f.due_date} onChange={(v) => setF({ ...f, due_date: v })} required /><TextInput label="Max marks (optional)" type="number" value={f.max_marks} onChange={(v) => setF({ ...f, max_marks: v })} /></div>
        <div><label className="label">Attachment (optional)</label><input type="file" className="text-sm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
        <Checkbox label="Publish now and notify parents" checked={f.publish} onChange={(v) => setF({ ...f, publish: v })} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={busy || !pair}>{busy ? "Saving…" : "Save"}</button></div>
      </form>
    </Modal>
  );
}

interface Sub { enrollment_id: string; roll_number: number | null; name: string; status: string; submitted_at: string | null; file_url: string | null; marks_obtained: number | null; teacher_feedback: string | null }
interface SubList { total: number; completed: number; items: Sub[] }

function AssignmentDetail({ a, onClose, onChanged }: { a: Assignment; onClose: () => void; onChanged: () => void }) {
  const { can, me } = useAuth();
  const run = useAction();
  const q = useGet<SubList>(["assignment-subs", a.id], `/assignments/${a.id}/submissions`);
  const [edits, setEdits] = useState<Record<string, Partial<Sub>>>({});
  const [status, setStatus] = useState(a.status);
  const mine = a.teacher_id === (me as unknown as { teacher_id?: string } | null)?.teacher_id || can("dashboard:admin");
  const canEdit = mine && can("assignments:update");
  const dirty = Object.keys(edits).length > 0;
  const patch = (id: string, p: Partial<Sub>) => setEdits((s) => ({ ...s, [id]: { ...s[id], ...p } }));
  const save = async (rows: Sub[]) => {
    const items = rows.filter((r) => edits[r.enrollment_id]).map((r) => { const m = { ...r, ...edits[r.enrollment_id] }; return { enrollment_id: r.enrollment_id, status: m.status, marks_obtained: m.marks_obtained == null || (m.marks_obtained as unknown) === "" ? null : Number(m.marks_obtained), teacher_feedback: m.teacher_feedback || null }; });
    if (await run(() => api.put(`/assignments/${a.id}/submissions`, { items }), "Submissions saved")) { setEdits({}); q.refetch(); }
  };
  const act = async (fn: () => Promise<unknown>, msg: string, next?: string) => { if (await run(fn, msg)) { if (next) setStatus(next); onChanged(); } };
  return (
    <Modal open wide title={a.title} onClose={onClose}>
      <div className="mb-4 space-y-1 text-sm">
        <div className="flex flex-wrap items-center gap-2"><Badge tone={status === "published" ? "good" : status === "closed" ? "neutral" : "warn"}>{status}</Badge><span className="text-ink-soft">Due {fmtDate(a.due_date)}{a.max_marks ? ` · ${a.max_marks} marks` : ""}</span></div>
        {a.description && <p className="whitespace-pre-wrap">{a.description}</p>}
        {a.attachment_url && <button className="text-brand-700 underline" onClick={() => openProtectedFile(a.attachment_url!).catch(() => undefined)}>Open attachment</button>}
      </div>
      {canEdit && <div className="mb-4 flex flex-wrap gap-2">
        {status === "draft" && <button className="btn-primary" onClick={() => act(() => api.post(`/assignments/${a.id}/publish`), "Published", "published")}>Publish</button>}
        {status === "published" && <button className="btn-ghost border border-black/10" onClick={() => act(() => api.patch(`/assignments/${a.id}`, { status: "closed" }), "Assignment closed", "closed")}>Close</button>}
        <button className="btn-ghost text-red-700" onClick={async () => { if (confirm("Delete this assignment?")) { await act(() => api.delete(`/assignments/${a.id}`), "Assignment deleted"); onClose(); } }}>Delete</button>
      </div>}
      {status === "draft" ? <Empty>Publish the assignment to record submissions.</Empty> : (
        <Loading q={q}>{(d) => (
          <>
            <p className="mb-2 text-sm text-ink-soft">{d.completed} of {d.total} students have submitted</p>
            <div className="overflow-x-auto"><table className="w-full"><thead><tr><th className="th">Student</th><th className="th">Status</th>{a.max_marks && <th className="th">Marks</th>}<th className="th">Feedback</th><th className="th">Work</th></tr></thead>
              <tbody>{d.items.map((s) => { const m = { ...s, ...edits[s.enrollment_id] }; const ro = !(mine && can("assignments:grade")); return (
                <tr key={s.enrollment_id} className="border-t border-black/5">
                  <td className="td">{s.roll_number ?? ""} {s.name}</td>
                  <td className="td"><select className="input !py-1" disabled={ro} value={m.status} onChange={(e) => patch(s.enrollment_id, { status: e.target.value })}>{["pending", "submitted", "late", "checked"].map((v) => <option key={v}>{v}</option>)}</select></td>
                  {a.max_marks && <td className="td w-24"><input className="input !py-1" type="number" min={0} max={a.max_marks} disabled={ro} value={m.marks_obtained ?? ""} onChange={(e) => patch(s.enrollment_id, { marks_obtained: e.target.value === "" ? null : Number(e.target.value) })} /></td>}
                  <td className="td"><input className="input !py-1" disabled={ro} value={m.teacher_feedback ?? ""} onChange={(e) => patch(s.enrollment_id, { teacher_feedback: e.target.value })} /></td>
                  <td className="td">{s.file_url ? <button className="text-brand-700 underline" onClick={() => openProtectedFile(s.file_url!).catch(() => undefined)}>View</button> : "–"}</td>
                </tr>); })}</tbody></table></div>
            {mine && can("assignments:grade") && <div className="mt-4 flex justify-end"><button className="btn-primary" disabled={!dirty} onClick={() => save(d.items)}>Save grading</button></div>}
          </>)}</Loading>)}
    </Modal>
  );
}

/* ---------- parent ---------- */
function ParentAssignments() {
  const { children, id, setId } = useChild();
  const { sectionId } = useChildSection(id);
  const list = usePaged<Assignment>("assignments-parent", "/assignments", { section_id: sectionId }, !!sectionId);
  const subj = useSubjectNames();
  const [open, setOpen] = useState<Assignment | null>(null);
  return (
    <div>
      <ChildPicker children={children} value={id} onChange={setId} />
      {sectionId && <Loading q={list}>{(d) => (
        <div className="card">
          <DataTable rows={d.items} rowKey={(r) => r.id} onRowClick={setOpen} empty="No homework has been set." columns={[
            { header: "Title", cell: (r) => <span className="font-medium">{r.title}</span> }, { header: "Subject", cell: (r) => subj(r.subject_id) }, { header: "Due", cell: (r) => fmtDate(r.due_date) },
            { header: "Status", cell: (r) => <Badge tone={r.status === "closed" ? "neutral" : "good"}>{r.status === "closed" ? "closed" : r.due_date < today() ? "overdue" : "open"}</Badge> }]} />
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
        </div>)}</Loading>}
      {open && <ParentDetail a={open} studentId={id} onClose={() => setOpen(null)} />}
    </div>
  );
}

function ParentDetail({ a, studentId, onClose }: { a: Assignment; studentId: string; onClose: () => void }) {
  const run = useAction();
  const q = useGet<SubList>(["assignment-subs", a.id, studentId], `/assignments/${a.id}/submissions`);
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const { me } = useAuth();
  const children = (me as unknown as { children?: { student_id: string; name: string }[] } | null)?.children ?? [];
  const mine = q.data?.items.find((s) => s.name === children.find((c) => c.student_id === studentId)?.name) ?? q.data?.items[0];
  const upload = async () => {
    const file = input.current?.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("student_id", studentId);
    fd.append("file", file);
    setBusy(true);
    if (await run(() => api.post(`/assignments/${a.id}/submit`, fd), "Work submitted")) { q.refetch(); if (input.current) input.current.value = ""; }
    setBusy(false);
  };
  return (
    <Modal open title={a.title} onClose={onClose}>
      <div className="space-y-2 text-sm">
        <p className="text-ink-soft">Due {fmtDate(a.due_date)}{a.max_marks ? ` · ${a.max_marks} marks` : ""}</p>
        {a.description && <p className="whitespace-pre-wrap">{a.description}</p>}
        {a.attachment_url && <button className="text-brand-700 underline" onClick={() => openProtectedFile(a.attachment_url!).catch(() => undefined)}>Open attachment</button>}
      </div>
      <div className="mt-4 border-t border-black/10 pt-4">
        {q.isLoading ? <p className="text-sm text-ink-soft">Loading…</p> : q.error || !mine ? <ErrorBox message="Could not load submission status." /> : (
          <div className="space-y-3 text-sm">
            <div className="flex items-center gap-2">Status: <Badge tone={mine.status === "checked" ? "good" : mine.status === "late" ? "warn" : "neutral"}>{mine.status}</Badge>{mine.marks_obtained != null && <span>Marks {mine.marks_obtained}{a.max_marks ? `/${a.max_marks}` : ""}</span>}</div>
            {mine.teacher_feedback && <p className="rounded-lg bg-brand-50 px-3 py-2">Teacher: {mine.teacher_feedback}</p>}
            {mine.file_url && <button className="text-brand-700 underline" onClick={() => openProtectedFile(mine.file_url!).catch(() => undefined)}>View submitted work</button>}
            {a.status === "published" && mine.status !== "checked" && (
              <div className="space-y-2"><label className="label">{mine.file_url ? "Replace submission" : "Upload work (photo or PDF)"}</label>
                <input ref={input} type="file" className="text-sm" /><div><button className="btn-primary" disabled={busy} onClick={upload}>{busy ? "Uploading…" : "Submit"}</button></div></div>)}
          </div>)}
      </div>
    </Modal>
  );
}

/* ---------- materials ---------- */
function Materials() {
  const { persona, can } = useAuth();
  const grades = useGrades();
  const [grade, setGrade] = useState("");
  const [subject, setSubject] = useState("");
  const subjects = useSubjects();
  const list = usePaged<Material>("materials", "/study-materials", { grade_id: grade, subject_id: subject });
  const [create, setCreate] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["materials"] });
  const subj = useSubjectNames();
  const open = (m: Material) => (m.file_url ? openProtectedFile(m.file_url) : Promise.resolve(window.open(m.external_url!, "_blank", "noopener"))).catch(() => undefined);
  return (
    <div>
      <Toolbar>
        <Pick label="Grade" value={grade} onChange={(v) => { setGrade(v); list.setPage(1); }} options={grades.options} placeholder="All grades" />
        <Pick label="Subject" value={subject} onChange={(v) => { setSubject(v); list.setPage(1); }} options={subjects.options} placeholder="All subjects" />
        {can("materials:create") && <div className="ml-auto !min-w-0"><button className="btn-primary" onClick={() => setCreate(true)}>Add material</button></div>}
      </Toolbar>
      <Loading q={list}>{(d) => (
        <div className="card">
          <DataTable rows={d.items} rowKey={(r) => r.id} empty="No study materials yet." columns={[
            { header: "Title", cell: (r) => <div><div className="font-medium">{r.title}</div>{r.description && <div className="text-xs text-ink-soft">{r.description}</div>}</div> },
            { header: "Grade", cell: (r) => grades.options.find((g) => g.value === String(r.grade_id))?.label ?? "" }, { header: "Subject", cell: (r) => subj(r.subject_id) },
            { header: "Type", cell: (r) => <span className="capitalize">{r.material_type}</span> },
            ...(persona === "parent" ? [] : [{ header: "Visible", cell: (r: Material) => <Badge tone={r.is_published ? "good" : "warn"}>{r.is_published ? "published" : "hidden"}</Badge> }]),
            { header: "", cell: (r) => <div className="flex gap-1"><button className="btn-ghost !py-1" onClick={() => open(r)}>Open</button>
              {can("materials:update") && persona !== "parent" && <><button className="btn-ghost !py-1" onClick={async () => { if (await run(() => api.patch(`/study-materials/${r.id}`, { is_published: !r.is_published }), "Updated")) refresh(); }}>{r.is_published ? "Hide" : "Publish"}</button>
                <button className="btn-ghost !py-1 text-red-700" onClick={async () => { if (confirm("Delete this material?") && await run(() => api.delete(`/study-materials/${r.id}`), "Deleted")) refresh(); }}>Delete</button></>}</div> }]} />
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
        </div>)}</Loading>
      {create && <CreateMaterial onClose={() => setCreate(false)} onDone={() => { setCreate(false); refresh(); }} />}
    </div>
  );
}

function CreateMaterial({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const grades = useGrades();
  const subjects = useSubjects();
  const { rows, classes } = useSectionOptions();
  const [f, setF] = useState({ grade_id: "", section_id: "", subject_id: "", title: "", description: "", material_type: "pdf", external_url: "", is_published: true });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((s) => ({ ...s, [k]: v, ...(k === "grade_id" ? { section_id: "" } : {}) }));
  const sections = useMemo<Opt[]>(() => {
    const src = rows.length ? rows.map((r) => ({ id: r.id, grade_id: r.grade_id, label: `${r.grade} ${r.name}` })) : classes.map((c) => ({ id: c.section_id, grade_id: c.grade_id, label: `${c.grade} ${c.section}` }));
    const seen = new Map<string, Opt>();
    src.filter((s) => String(s.grade_id) === f.grade_id).forEach((s) => seen.set(s.id, { value: s.id, label: s.label }));
    return [...seen.values()];
  }, [rows, classes, f.grade_id]);
  const needsLink = f.material_type === "link";
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(async () => {
      const file_url = !needsLink && file ? await uploadFile(file) : null;
      await api.post("/study-materials", { grade_id: Number(f.grade_id), section_id: f.section_id || null, subject_id: f.subject_id, title: f.title, description: f.description || null, material_type: f.material_type, file_url, external_url: f.external_url || null, is_published: f.is_published });
    }, "Material added");
    setBusy(false);
    if (ok) onDone();
  };
  return (
    <Modal open title="Add study material" onClose={onClose}>
      <form className="space-y-3" onSubmit={submit}>
        <div className="grid grid-cols-2 gap-3"><SelectInput label="Grade" value={f.grade_id} onChange={set("grade_id")} options={grades.options} required /><SelectInput label="Section (optional)" value={f.section_id} onChange={set("section_id")} options={sections} placeholder="Whole grade" /></div>
        <SelectInput label="Subject" value={f.subject_id} onChange={set("subject_id")} options={subjects.options} required />
        <TextInput label="Title" value={f.title} onChange={set("title")} required />
        <TextArea label="Description" value={f.description} onChange={set("description")} rows={2} />
        <SelectInput label="Type" value={f.material_type} onChange={set("material_type")} options={["pdf", "image", "video", "link", "document", "audio"].map((v) => ({ value: v, label: v }))} />
        {needsLink ? <TextInput label="Link" type="url" value={f.external_url} onChange={set("external_url")} required /> : <div><label className="label">File</label><input type="file" className="text-sm" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} /><p className="mt-1 text-xs text-ink-faint">Up to 15 MB.</p></div>}
        <Checkbox label="Visible to parents" checked={f.is_published} onChange={(v) => setF((s) => ({ ...s, is_published: v }))} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={busy}>{busy ? "Saving…" : "Add"}</button></div>
      </form>
    </Modal>
  );
}
