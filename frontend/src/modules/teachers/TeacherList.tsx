import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, Pager, SelectInput, TextArea, TextInput, opts, useAction, usePaged } from "@/components/kit";
import { Grade, nn, nnum, useGrades } from "../administration/lookups";
import { CredentialsModal, FormActions } from "../administration/shared";
import { CATEGORIES, TeacherRow } from "./types";

export function GradeChecks({ grades, value, onChange }: { grades: Grade[]; value: number[]; onChange: (v: number[]) => void }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-2">
      {grades.map((g) => <Checkbox key={g.id} label={g.name} checked={value.includes(g.id)} onChange={(on) => onChange(on ? [...value, g.id] : value.filter((x) => x !== g.id))} />)}
    </div>
  );
}

function CreateTeacher({ onCancel, onCreated }: { onCancel: () => void; onCreated: (id: string, cred: { identifier: string; password: string } | null) => void }) {
  const grades = useGrades();
  const [f, setF] = useState({
    first_name: "", last_name: "", phone: "", email: "", gender: "", date_of_birth: "", joining_date: new Date().toISOString().slice(0, 10),
    designation: "", employment_type: "full_time", salary: "", address: "", employee_code: "",
    teacher_category: "subject_teacher", highest_qualification: "", experience_years: "", max_periods_per_week: "", bio: "",
  });
  const [gids, setGids] = useState<number[]>([]);
  const [login, setLogin] = useState(true);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const t = (k: keyof typeof f, label: string, extra: { type?: string; required?: boolean; hint?: string } = {}) =>
    <TextInput label={label} value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} {...extra} />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body = {
      first_name: f.first_name.trim(), last_name: f.last_name.trim(), phone: f.phone.trim(), email: nn(f.email), gender: nn(f.gender),
      date_of_birth: nn(f.date_of_birth), joining_date: f.joining_date, designation: nn(f.designation), employment_type: f.employment_type,
      salary: nnum(f.salary), address: nn(f.address), employee_code: nn(f.employee_code), staff_type: "teaching",
      create_login: login, role_names: login ? [f.teacher_category === "subject_teacher" ? "teacher" : "specialist"] : [],
      teacher: {
        teacher_category: f.teacher_category, highest_qualification: nn(f.highest_qualification), experience_years: nnum(f.experience_years),
        max_periods_per_week: nnum(f.max_periods_per_week), bio: nn(f.bio), grade_ids: gids,
      },
    };
    setBusy(true);
    let id: string | null = null; let cred: { identifier: string; password: string } | null = null;
    const ok = await run(async () => {
      const d = (await api.post("/teachers", body)).data;
      id = d.teacher_id; if (d.login) cred = { identifier: d.login.identifier, password: d.login.temporary_password };
    }, "Teacher added");
    setBusy(false);
    if (!ok) return;
    qc.invalidateQueries({ queryKey: ["teachers"] });
    if (id) onCreated(id, cred);
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        {t("first_name", "First name", { required: true })}{t("last_name", "Last name", { required: true })}
        <SelectInput label="Gender" value={f.gender} onChange={(v) => setF({ ...f, gender: v })} options={[{ value: "male", label: "Male" }, { value: "female", label: "Female" }, { value: "other", label: "Other" }]} />
        {t("phone", "Phone", { required: true })}{t("email", "Email", { type: "email" })}{t("date_of_birth", "Date of birth", { type: "date" })}
        {t("joining_date", "Joining date", { type: "date", required: true })}{t("designation", "Designation")}
        <SelectInput label="Employment type" value={f.employment_type} onChange={(v) => setF({ ...f, employment_type: v })} placeholder="Type"
          options={["full_time", "part_time", "visiting_consultant", "contract"].map((x) => ({ value: x, label: x.replace(/_/g, " ") }))} />
        {t("salary", "Salary", { type: "number" })}{t("employee_code", "Employee code", { hint: "Blank to auto-generate" })}
        <div className="sm:col-span-3">{t("address", "Address")}</div>
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        <SelectInput label="Category" value={f.teacher_category} onChange={(v) => setF({ ...f, teacher_category: v })} options={CATEGORIES} placeholder="Category" />
        {t("highest_qualification", "Highest qualification")}{t("experience_years", "Experience (years)", { type: "number" })}{t("max_periods_per_week", "Max periods / week", { type: "number" })}
      </div>
      <TextArea label="Bio" value={f.bio} onChange={(v) => setF({ ...f, bio: v })} rows={2} />
      <div><label className="label">Grades eligible to teach</label><Loading q={grades}>{(d) => <GradeChecks grades={d.items} value={gids} onChange={setGids} />}</Loading></div>
      <Checkbox label="Create a sign-in account (a temporary password is shown once; needs email or phone)" checked={login} onChange={setLogin} />
      <FormActions onCancel={onCancel} busy={busy} label="Add teacher" />
    </form>
  );
}

export default function TeacherList() {
  const nav = useNavigate();
  const { can } = useAuth();
  const [category, setCategory] = useState("");
  const [grade, setGrade] = useState("");
  const [spec, setSpec] = useState("");
  const list = usePaged<TeacherRow>("teachers", "/teachers", { category, grade_id: grade, specialization: spec });
  const grades = useGrades();
  const [open, setOpen] = useState(false);
  const [cred, setCred] = useState<{ identifier: string; password: string; id: string } | null>(null);
  const gname = (id: number) => grades.data?.items.find((g) => g.id === id)?.name ?? id;
  const reset = (fn: () => void) => { fn(); list.setPage(1); };

  return (
    <>
      <PageHeader title="Teachers" subtitle="Teaching staff, grade eligibility and assignments."
        actions={can("teachers:create") && <button className="btn-primary" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Add teacher</button>} />
      <Section title="Teaching staff">
        <div className="mb-3 grid gap-3 sm:grid-cols-3">
          <select className="input" value={category} onChange={(e) => reset(() => setCategory(e.target.value))}>
            <option value="">All categories</option>{CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
          <select className="input" value={grade} onChange={(e) => reset(() => setGrade(e.target.value))}>
            <option value="">All grades</option>{opts(grades.data?.items, (g) => String(g.id), (g) => g.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <input className="input" placeholder="Specialization" value={spec} onChange={(e) => reset(() => setSpec(e.target.value))} />
        </div>
        <Loading q={list}>{(d) => (
          <>
            <DataTable rows={d.items} rowKey={(t) => t.id} onRowClick={(t) => nav(`/teachers/${t.id}`)} empty="No teachers found."
              columns={[
                { header: "Code", cell: (t) => t.employee_code },
                { header: "Name", cell: (t) => <span className="font-medium">{t.first_name} {t.last_name}</span> },
                { header: "Category", cell: (t) => <span className="capitalize">{t.teacher_category.replace(/_/g, " ")}</span> },
                { header: "Grades", cell: (t) => t.grade_ids.length ? t.grade_ids.map(gname).join(", ") : "–" },
                { header: "Phone", cell: (t) => t.phone },
                { header: "Status", cell: (t) => <Badge>{t.status}</Badge> },
              ]} />
            <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
          </>
        )}</Loading>
      </Section>
      <Modal wide title="Add teacher" open={open} onClose={() => setOpen(false)}>
        {open && <CreateTeacher onCancel={() => setOpen(false)} onCreated={(id, c) => { setOpen(false); if (c) setCred({ ...c, id }); else nav(`/teachers/${id}`); }} />}
      </Modal>
      <CredentialsModal title="Teacher login created" identifier={cred?.identifier} password={cred?.password ?? null} onClose={() => { const id = cred?.id; setCred(null); if (id) nav(`/teachers/${id}`); }} />
    </>
  );
}
