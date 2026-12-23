import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section, Stat } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, SelectInput, Tabs, TextArea, TextInput, fmtDate, opts, useAction, useGet } from "@/components/kit";
import { nn, nnum, sectionLabel, useGrades, useSections, useSubjects } from "../administration/lookups";
import { FormActions } from "../administration/shared";
import { GradeChecks } from "./TeacherList";
import { CATEGORIES, Specialization, TeacherFull } from "./types";

interface Workload { periods_per_week: number; max_periods_per_week: number | null; over_limit: boolean; sections_handled: number; subjects_handled: number }

function EditForm({ t, onDone }: { t: TeacherFull; onDone: () => void }) {
  const init = { first_name: t.first_name, last_name: t.last_name, phone: t.phone, email: t.email ?? "", designation: t.designation ?? "", teacher_category: t.teacher_category,
    highest_qualification: t.highest_qualification ?? "", experience_years: String(t.experience_years ?? ""), max_periods_per_week: String(t.max_periods_per_week ?? ""), bio: t.bio ?? "" };
  const [f, setF] = useState(init);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {};
    (Object.keys(init) as (keyof typeof init)[]).forEach((k) => {
      if (f[k] === init[k]) return;
      body[k] = k === "experience_years" || k === "max_periods_per_week" ? nnum(f[k]) : k === "first_name" || k === "last_name" || k === "phone" || k === "teacher_category" ? f[k].trim() : nn(f[k]);
    });
    if (Object.keys(body).length === 0) { onDone(); return; }
    setBusy(true);
    const ok = await run(() => api.patch(`/teachers/${t.id}`, body), "Teacher updated");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["teacher", t.id] }); qc.invalidateQueries({ queryKey: ["teachers"] }); onDone(); }
  };
  const x = (k: keyof typeof f, label: string, type?: string, required?: boolean) => <TextInput label={label} type={type} required={required} value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} />;
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        {x("first_name", "First name", "text", true)}{x("last_name", "Last name", "text", true)}{x("phone", "Phone", "text", true)}{x("email", "Email", "email")}{x("designation", "Designation")}
        <SelectInput label="Category" value={f.teacher_category} onChange={(v) => setF({ ...f, teacher_category: v })} options={CATEGORIES} placeholder="Category" />
        {x("highest_qualification", "Highest qualification")}{x("experience_years", "Experience (years)", "number")}{x("max_periods_per_week", "Max periods / week", "number")}
      </div>
      <TextArea label="Bio" value={f.bio} onChange={(v) => setF({ ...f, bio: v })} rows={2} />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

function StatusForm({ t, onDone }: { t: TeacherFull; onDone: () => void }) {
  const [status, setStatus] = useState(t.status);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.patch(`/staff/${t.staff_id}`, { status }), "Status updated");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["teacher", t.id] }); qc.invalidateQueries({ queryKey: ["teachers"] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <SelectInput label="Employment status" value={status} onChange={setStatus} options={["active", "on_leave", "resigned"].map((x) => ({ value: x, label: x.replace("_", " ") }))} />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

function Overview({ t }: { t: TeacherFull }) {
  const { can } = useAuth();
  const w = useGet<Workload>(["workload", t.id], `/teachers/${t.id}/workload`);
  const grades = useGrades();
  const gname = (id: number) => grades.data?.items.find((g) => g.id === id)?.name ?? String(id);
  const R = ({ k, v }: { k: string; v: React.ReactNode }) => <div><dt className="label">{k}</dt><dd className="text-sm">{v || "–"}</dd></div>;
  return (
    <div className="space-y-4">
      {w.data && (
        <div className="grid gap-3 sm:grid-cols-4">
          <Stat label="Periods / week" value={w.data.periods_per_week} tone={w.data.over_limit ? "warn" : "default"} hint={w.data.max_periods_per_week ? `Limit ${w.data.max_periods_per_week}` : "No limit set"} />
          <Stat label="Sections" value={w.data.sections_handled} /><Stat label="Subjects" value={w.data.subjects_handled} />
          <Stat label="Coordinator of" value={t.coordinator_of.length ? t.coordinator_of.map((c) => `${c.grade}-${c.section}`).join(", ") : "–"} />
        </div>
      )}
      <Section title="Details">
        <dl className="grid gap-4 sm:grid-cols-3">
          <R k="Employee code" v={t.employee_code} /><R k="Phone" v={t.phone} /><R k="Email" v={t.email} />
          <R k="Designation" v={t.designation} /><R k="Employment" v={<span className="capitalize">{t.employment_type.replace(/_/g, " ")}</span>} /><R k="Joined" v={fmtDate(t.joining_date)} />
          <R k="Qualification" v={t.highest_qualification} /><R k="Experience" v={t.experience_years != null ? `${t.experience_years} years` : null} />
          <R k="Eligible grades" v={t.grade_ids.map(gname).join(", ")} />
          {can("staff:read") && <><R k="Date of birth" v={fmtDate(t.date_of_birth)} /><R k="Emergency contact" v={[t.emergency_contact_name, t.emergency_contact_phone].filter(Boolean).join(" · ")} />{t.salary != null && <R k="Salary" v={Number(t.salary).toLocaleString("en-IN")} />}</>}
          <div className="sm:col-span-3"><R k="Bio" v={t.bio} /></div>
        </dl>
      </Section>
    </div>
  );
}

function Qualifications({ t }: { t: TeacherFull }) {
  const { can } = useAuth();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ degree: "", institution: "", year: "" });
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.post(`/teachers/${t.id}/qualifications`, { degree: f.degree.trim(), institution: nn(f.institution), year: nnum(f.year) }), "Qualification added");
    setBusy(false);
    if (ok) { setOpen(false); setF({ degree: "", institution: "", year: "" }); qc.invalidateQueries({ queryKey: ["teacher", t.id] }); }
  };
  return (
    <Section title="Qualifications" action={can("teachers:update") && <button className="btn-ghost !py-1" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Add</button>}>
      <DataTable rows={t.qualifications} rowKey={(q) => q.id} empty="No qualifications recorded."
        columns={[{ header: "Degree", cell: (q) => q.degree }, { header: "Institution", cell: (q) => q.institution ?? "–" }, { header: "Year", cell: (q) => q.year ?? "–" }]} />
      <Modal title="Add qualification" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={add} className="space-y-3">
          <TextInput label="Degree" required value={f.degree} onChange={(v) => setF({ ...f, degree: v })} />
          <TextInput label="Institution" value={f.institution} onChange={(v) => setF({ ...f, institution: v })} />
          <TextInput label="Year" type="number" value={f.year} onChange={(v) => setF({ ...f, year: v })} />
          <FormActions onCancel={() => setOpen(false)} busy={busy} />
        </form>
      </Modal>
    </Section>
  );
}

function GradesCard({ t }: { t: TeacherFull }) {
  const { can } = useAuth();
  const grades = useGrades();
  const [open, setOpen] = useState(false);
  const [ids, setIds] = useState<number[]>(t.grade_ids);
  const [prim, setPrim] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.put(`/teachers/${t.id}/grades`, { grade_ids: ids, primary_grade_ids: prim.filter((p) => ids.includes(p)) }), "Grade eligibility saved");
    setBusy(false);
    if (ok) { setOpen(false); qc.invalidateQueries({ queryKey: ["teacher", t.id] }); qc.invalidateQueries({ queryKey: ["teachers"] }); }
  };
  return (
    <Section title="Grade eligibility" action={can("teachers:update") && <button className="btn-ghost !py-1" onClick={() => { setIds(t.grade_ids); setPrim([]); setOpen(true); }}>Edit</button>}>
      <Loading q={grades}>{(d) => <div className="flex flex-wrap gap-2">{t.grade_ids.length ? d.items.filter((g) => t.grade_ids.includes(g.id)).map((g) => <Badge key={g.id} tone="good">{g.name}</Badge>) : <span className="text-sm text-ink-faint">Not eligible for any grade yet.</span>}</div>}</Loading>
      <Modal title="Grade eligibility" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={save} className="space-y-3">
          <Loading q={grades}>{(d) => (<>
            <div><label className="label">Eligible grades</label><GradeChecks grades={d.items} value={ids} onChange={setIds} /></div>
            <div><label className="label">Primary grades (optional)</label><GradeChecks grades={d.items.filter((g) => ids.includes(g.id))} value={prim} onChange={setPrim} /></div>
          </>)}</Loading>
          <p className="text-xs text-ink-faint">A grade cannot be removed while the teacher has assignments in it.</p>
          <FormActions onCancel={() => setOpen(false)} busy={busy} />
        </form>
      </Modal>
    </Section>
  );
}

function Assignments({ t }: { t: TeacherFull }) {
  const { can } = useAuth();
  const sections = useSections(undefined, can("sections:read"));
  const [open, setOpen] = useState(false);
  const [coordOpen, setCoordOpen] = useState(false);
  const [sec, setSec] = useState("");
  const [sub, setSub] = useState("");
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const eligible = (sections.data?.items ?? []).filter((s) => t.grade_ids.includes(s.grade_id));
  const gradeId = eligible.find((s) => s.id === sec)?.grade_id;
  const mapped = useGet<{ items: { subject_id: string; name: string }[] }>(["grade-subjects", gradeId], `/grades/${gradeId}/subjects`, {}, !!gradeId && open);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["teacher", t.id] }); qc.invalidateQueries({ queryKey: ["workload", t.id] }); qc.invalidateQueries({ queryKey: ["sections"] }); };

  const assign = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.post("/teaching-assignments", { section_id: sec, subject_id: sub, teacher_id: t.id }), "Assignment added");
    setBusy(false);
    if (ok) { setOpen(false); setSec(""); setSub(""); refresh(); }
  };
  const remove = async (id: string) => {
    if (!window.confirm("Remove this teaching assignment?")) return;
    if (await run(() => api.delete(`/teaching-assignments/${id}`), "Assignment removed")) refresh();
  };
  const coord = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.put(`/sections/${sec}/coordinator`, { teacher_id: t.id }), "Coordinator assigned");
    setBusy(false);
    if (ok) { setCoordOpen(false); setSec(""); refresh(); }
  };
  const uncoord = async (sectionId: string) => {
    if (await run(() => api.put(`/sections/${sectionId}/coordinator`, { teacher_id: null }), "Coordinator removed")) refresh();
  };

  return (
    <div className="space-y-4">
      <Section title="Teaching assignments (current year)" action={can("teaching:assign") && <button className="btn-ghost !py-1" onClick={() => { setSec(""); setSub(""); setOpen(true); }}><Plus className="h-4 w-4" /> Assign</button>}>
        <DataTable rows={t.assignments} rowKey={(a) => a.id} empty="No teaching assignments this year."
          columns={[
            { header: "Class", cell: (a) => `${a.grade} – ${a.section}` }, { header: "Subject", cell: (a) => a.subject }, { header: "Periods / week", cell: (a) => a.periods_per_week ?? "–" },
            { header: "", className: "text-right", cell: (a) => can("teaching:assign") && <button className="btn-ghost !px-2 !py-1 text-red-600" onClick={() => remove(a.id)} aria-label="Remove"><Trash2 className="h-4 w-4" /></button> },
          ]} />
      </Section>
      <Section title="Class coordinator" action={can("sections:update") && <button className="btn-ghost !py-1" onClick={() => { setSec(""); setCoordOpen(true); }}><Plus className="h-4 w-4" /> Assign section</button>}>
        {t.coordinator_of.length === 0 ? <p className="text-sm text-ink-faint">Not a coordinator this year.</p> : (
          <ul className="space-y-2">{t.coordinator_of.map((c) => (
            <li key={c.section_id} className="flex items-center justify-between text-sm"><span>{c.grade} – {c.section}</span>
              {can("sections:update") && <button className="btn-ghost !py-1 text-red-600" onClick={() => uncoord(c.section_id)}>Remove</button>}</li>))}</ul>
        )}
      </Section>
      <Modal title="Assign subject" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={assign} className="space-y-3">
          <SelectInput label="Section" required value={sec} onChange={(v) => { setSec(v); setSub(""); }} options={opts(eligible, (s) => s.id, sectionLabel)} />
          {sec && <SelectInput label="Subject" required value={sub} onChange={setSub} options={opts(mapped.data?.items, (s) => s.subject_id, (s) => s.name)} />}
          <p className="text-xs text-ink-faint">Only sections in grades this teacher is eligible for are listed. A subject can have one teacher per section.</p>
          <FormActions onCancel={() => setOpen(false)} busy={busy} label="Assign" />
        </form>
      </Modal>
      <Modal title="Assign as class coordinator" open={coordOpen} onClose={() => setCoordOpen(false)}>
        <form onSubmit={coord} className="space-y-3">
          <SelectInput label="Section" required value={sec} onChange={setSec} options={opts(eligible, (s) => s.id, (s) => sectionLabel(s) + (s.coordinator_name ? ` (now ${s.coordinator_name})` : ""))} />
          <FormActions onCancel={() => setCoordOpen(false)} busy={busy} label="Assign" />
        </form>
      </Modal>
    </div>
  );
}

function Specializations({ t }: { t: TeacherFull }) {
  const { can } = useAuth();
  const subjects = useSubjects(can("subjects:read"));
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<{ specialization: string; subject_id: string; is_consultant: boolean; fee: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const start = () => { setRows(t.specializations.map((s: Specialization) => ({ specialization: s.specialization, subject_id: s.subject_id ?? "", is_consultant: s.is_consultant, fee: String(s.consultant_fee_per_session ?? "") }))); setOpen(true); };
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const items = rows.filter((r) => r.specialization.trim()).map((r) => ({ specialization: r.specialization.trim(), subject_id: nn(r.subject_id), is_consultant: r.is_consultant, consultant_fee_per_session: r.is_consultant ? nnum(r.fee) : null, available_days: null }));
    setBusy(true);
    const ok = await run(() => api.put(`/teachers/${t.id}/specializations`, { items }), "Specializations saved");
    setBusy(false);
    if (ok) { setOpen(false); qc.invalidateQueries({ queryKey: ["teacher", t.id] }); qc.invalidateQueries({ queryKey: ["teachers"] }); }
  };
  const set = (i: number, p: Partial<(typeof rows)[number]>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...p } : r)));
  return (
    <Section title="Specializations" action={can("teachers:update") && <button className="btn-ghost !py-1" onClick={start}>Edit</button>}>
      <DataTable rows={t.specializations} rowKey={(s) => s.id ?? s.specialization} empty="No specializations recorded."
        columns={[{ header: "Specialization", cell: (s) => s.specialization }, { header: "Consultant", cell: (s) => (s.is_consultant ? "Yes" : "No") }, { header: "Fee / session", cell: (s) => s.consultant_fee_per_session ?? "–" }]} />
      <Modal wide title="Specializations" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={save} className="space-y-3">
          {rows.map((r, i) => (
            <div key={i} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto_6rem_auto]">
              <TextInput label="Specialization" value={r.specialization} onChange={(v) => set(i, { specialization: v })} />
              <SelectInput label="Subject" value={r.subject_id} onChange={(v) => set(i, { subject_id: v })} placeholder="None" options={opts(subjects.data?.items, (s) => s.id, (s) => s.name)} />
              <div className="pb-2"><Checkbox label="Consultant" checked={r.is_consultant} onChange={(v) => set(i, { is_consultant: v })} /></div>
              <TextInput label="Fee" type="number" value={r.fee} onChange={(v) => set(i, { fee: v })} />
              <button type="button" className="btn-ghost !px-2 text-red-600" onClick={() => setRows(rows.filter((_, j) => j !== i))} aria-label="Remove"><Trash2 className="h-4 w-4" /></button>
            </div>
          ))}
          <button type="button" className="btn-ghost" onClick={() => setRows([...rows, { specialization: "", subject_id: "", is_consultant: false, fee: "" }])}><Plus className="h-4 w-4" /> Add row</button>
          <FormActions onCancel={() => setOpen(false)} busy={busy} />
        </form>
      </Modal>
    </Section>
  );
}

export default function TeacherDetail() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const q = useGet<TeacherFull>(["teacher", id], `/teachers/${id}`);
  const [tab, setTab] = useState("overview");
  const [modal, setModal] = useState<"edit" | "status" | null>(null);
  return (
    <Loading q={q}>{(t) => (
      <>
        <PageHeader title={`${t.first_name} ${t.last_name}`} subtitle={`${t.employee_code} · ${t.teacher_category.replace(/_/g, " ")}`}
          actions={<div className="flex gap-2">
            <Link to="/teachers" className="btn-ghost">Back</Link>
            {can("staff:update") && <button className="btn-ghost" onClick={() => setModal("status")}>Change status</button>}
            {can("teachers:update") && <button className="btn-primary" onClick={() => setModal("edit")}>Edit</button>}
          </div>} />
        <div className="mb-3"><Badge>{t.status}</Badge></div>
        <Tabs value={tab} onChange={setTab} tabs={[{ id: "overview", label: "Overview" }, { id: "assignments", label: "Assignments & coordinator" }, { id: "profile", label: "Qualifications & grades" }, { id: "spec", label: "Specializations" }]} />
        {tab === "overview" && <Overview t={t} />}
        {tab === "assignments" && <Assignments t={t} />}
        {tab === "profile" && <div className="space-y-4"><Qualifications t={t} /><GradesCard t={t} /></div>}
        {tab === "spec" && <Specializations t={t} />}
        <Modal wide title="Edit teacher" open={modal === "edit"} onClose={() => setModal(null)}>{modal === "edit" && <EditForm t={t} onDone={() => setModal(null)} />}</Modal>
        <Modal title="Employment status" open={modal === "status"} onClose={() => setModal(null)}>{modal === "status" && <StatusForm t={t} onDone={() => setModal(null)} />}</Modal>
      </>
    )}</Loading>
  );
}
