import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Camera } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section, Stat, money } from "@/components/ui";
import { Badge, Checkbox, Loading, Modal, SelectInput, Tabs, TextArea, TextInput, fmtDate, useAction, useGet, useToast } from "@/components/kit";
import { FormActions } from "../administration/shared";
import { GENDERS } from "./AdmissionForm";
import GuardiansTab from "./GuardiansTab";
import EnrollmentTab from "./EnrollmentTab";
import DocumentsTab from "./DocumentsTab";
import { useBlobUrl } from "./files";
import type { StudentFull } from "./types";

interface Summary {
  attendance: { percentage: number | null; days_marked: number; present: number; absent: number };
  latest_report_card: { term_name: string; percentage: number | null; overall_grade: string | null; status: string } | null;
  fee_dues: number | string | null; achievements_count: number;
}

const EDIT_KEYS = ["first_name", "middle_name", "last_name", "gender", "date_of_birth", "admission_date", "blood_group", "religion", "community", "nationality", "mother_tongue",
  "address_line1", "address_line2", "city", "state", "postal_code", "medical_conditions", "allergies", "special_needs", "emergency_contact_name", "emergency_contact_phone"] as const;
const LABELS: Record<string, string> = { first_name: "First name", middle_name: "Middle name", last_name: "Last name", gender: "Gender", date_of_birth: "Date of birth", admission_date: "Admission date",
  blood_group: "Blood group", religion: "Religion", community: "Community", nationality: "Nationality", mother_tongue: "Mother tongue", address_line1: "Address line 1", address_line2: "Address line 2",
  city: "City", state: "State", postal_code: "Postal code", medical_conditions: "Medical conditions", allergies: "Allergies", special_needs: "Special needs",
  emergency_contact_name: "Emergency contact", emergency_contact_phone: "Emergency phone" };
const DATE_KEYS = new Set(["date_of_birth", "admission_date"]);
const AREA_KEYS = new Set(["medical_conditions", "allergies", "special_needs"]);
const REQUIRED = new Set(["first_name", "last_name", "gender", "date_of_birth", "admission_date"]);

function EditForm({ s, onDone }: { s: StudentFull; onDone: () => void }) {
  const init = Object.fromEntries(EDIT_KEYS.map((k) => [k, String(s[k] ?? "")])) as Record<string, string>;
  const [f, setF] = useState<Record<string, string>>({ ...init, aadhaar_number: "" });
  const [transport, setTransport] = useState(s.transport_required);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const toast = useToast();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {};
    for (const k of EDIT_KEYS) if (f[k] !== init[k]) body[k] = f[k].trim() === "" && !REQUIRED.has(k) ? null : f[k].trim();
    if (transport !== s.transport_required) body.transport_required = transport;
    if (f.aadhaar_number) {
      if (!/^\d{12}$/.test(f.aadhaar_number)) { toast("Aadhaar number must be 12 digits", "err"); return; }
      body.aadhaar_number = f.aadhaar_number;
    }
    if (Object.keys(body).length === 0) { onDone(); return; }
    setBusy(true);
    const ok = await run(() => api.patch(`/students/${s.id}`, body), "Student updated");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["student", s.id] }); qc.invalidateQueries({ queryKey: ["students"] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        {EDIT_KEYS.map((k) => k === "gender"
          ? <SelectInput key={k} label={LABELS[k]} required value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} options={GENDERS} />
          : AREA_KEYS.has(k)
            ? <TextArea key={k} label={LABELS[k]} value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} rows={2} />
            : <TextInput key={k} label={LABELS[k]} type={DATE_KEYS.has(k) ? "date" : "text"} required={REQUIRED.has(k)} value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} />)}
        <TextInput label="Aadhaar number" value={f.aadhaar_number} onChange={(v) => setF({ ...f, aadhaar_number: v })} hint={s.aadhaar_masked ? `On file: ${s.aadhaar_masked}. Enter 12 digits to replace.` : "12 digits"} />
      </div>
      <Checkbox label="Needs school transport" checked={transport} onChange={setTransport} />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

function StatusForm({ s, onDone }: { s: StudentFull; onDone: () => void }) {
  const [status, setStatus] = useState(s.status);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.post(`/students/${s.id}/status`, { status, notes: notes.trim() || null }), "Status updated");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["student", s.id] }); qc.invalidateQueries({ queryKey: ["students"] }); qc.invalidateQueries({ queryKey: ["history", s.id] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <SelectInput label="Status" value={status} onChange={setStatus} options={["active", "transferred", "withdrawn", "graduated", "inactive"].map((x) => ({ value: x, label: x }))} />
      <p className="text-xs text-ink-faint">Transferred, withdrawn or graduated also closes the student's current enrollment and frees the seat.</p>
      <TextArea label="Notes" value={notes} onChange={setNotes} />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

const Row = ({ k, v }: { k: string; v: React.ReactNode }) => (
  <div><dt className="label">{k}</dt><dd className="text-sm">{v || "–"}</dd></div>
);

function ProfileTab({ s }: { s: StudentFull }) {
  const addr = [s.address_line1, s.address_line2, s.city, s.state, s.postal_code].filter(Boolean).join(", ");
  return (
    <div className="space-y-4">
      <Section title="Personal">
        <dl className="grid gap-4 sm:grid-cols-3">
          <Row k="Date of birth" v={fmtDate(s.date_of_birth)} /><Row k="Gender" v={<span className="capitalize">{s.gender}</span>} /><Row k="Blood group" v={s.blood_group} />
          <Row k="Nationality" v={s.nationality} /><Row k="Religion" v={s.religion} /><Row k="Community" v={s.community} />
          <Row k="Mother tongue" v={s.mother_tongue} /><Row k="Aadhaar" v={s.aadhaar_masked} /><Row k="Admission date" v={fmtDate(s.admission_date)} />
          <Row k="Transport" v={s.transport_required ? "Required" : "Not required"} />
        </dl>
      </Section>
      <Section title="Address & emergency">
        <dl className="grid gap-4 sm:grid-cols-3">
          <div className="sm:col-span-3"><Row k="Address" v={addr} /></div>
          <Row k="Emergency contact" v={s.emergency_contact_name} /><Row k="Emergency phone" v={s.emergency_contact_phone} />
        </dl>
      </Section>
      <Section title="Health">
        <dl className="grid gap-4 sm:grid-cols-3"><Row k="Medical conditions" v={s.medical_conditions} /><Row k="Allergies" v={s.allergies} /><Row k="Special needs" v={s.special_needs} /></dl>
      </Section>
    </div>
  );
}

export default function StudentDetail() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const { can } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const q = useGet<StudentFull>(["student", id], `/students/${id}`);
  const summary = useGet<Summary>(["student-summary", id], `/students/${id}/summary`);
  const [tab, setTab] = useState("profile");
  const [modal, setModal] = useState<"edit" | "status" | null>(null);
  const photo = useBlobUrl(q.data?.photo_url);
  const canUpdate = can("students:update");

  const uploadPhoto = async (file: File | undefined) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    if (await run(() => api.post(`/students/${id}/photo`, fd), "Photo updated")) qc.invalidateQueries({ queryKey: ["student", id] });
  };
  const remove = async (s: StudentFull) => {
    if (!window.confirm(`Delete ${s.first_name} ${s.last_name}? Their seat will be freed.`)) return;
    if (await run(() => api.delete(`/students/${id}`), "Student deleted")) { qc.invalidateQueries({ queryKey: ["students"] }); nav("/students"); }
  };

  return (
    <Loading q={q}>{(s) => (
      <>
        <PageHeader title={[s.first_name, s.middle_name, s.last_name].filter(Boolean).join(" ")}
          subtitle={`${s.admission_number}${s.current_enrollment ? ` · ${s.current_enrollment.grade} – ${s.current_enrollment.section}` : ""}`}
          actions={<div className="flex flex-wrap gap-2">
            <Link to="/students" className="btn-ghost">Back</Link>
            {canUpdate && <button className="btn-ghost" onClick={() => setModal("status")}>Change status</button>}
            {canUpdate && <button className="btn-primary" onClick={() => setModal("edit")}>Edit</button>}
            {can("students:delete") && <button className="btn-ghost text-red-600" onClick={() => remove(s)}>Delete</button>}
          </div>} />
        <div className="mb-4 flex flex-wrap items-center gap-4">
          <div className="relative h-20 w-20 overflow-hidden rounded-full bg-brand-100">
            {photo ? <img src={photo} alt="" className="h-full w-full object-cover" /> : <div className="flex h-full items-center justify-center font-display text-2xl text-brand-700">{s.first_name[0]}{s.last_name[0]}</div>}
            {canUpdate && (
              <label className="absolute inset-x-0 bottom-0 flex cursor-pointer justify-center bg-black/50 py-0.5 text-white" title="Upload photo">
                <Camera className="h-3.5 w-3.5" /><input type="file" accept="image/*" className="hidden" onChange={(e) => { uploadPhoto(e.target.files?.[0]); e.target.value = ""; }} />
              </label>
            )}
          </div>
          <Badge>{s.status}</Badge>
        </div>
        {summary.data && (
          <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Attendance" value={summary.data.attendance.percentage != null ? `${summary.data.attendance.percentage}%` : "–"} hint={`${summary.data.attendance.days_marked} days marked`} />
            <Stat label="Latest result" value={summary.data.latest_report_card ? `${summary.data.latest_report_card.percentage ?? "–"}%` : "–"} hint={summary.data.latest_report_card ? `${summary.data.latest_report_card.term_name}${summary.data.latest_report_card.overall_grade ? ` · ${summary.data.latest_report_card.overall_grade}` : ""}` : "No report card yet"} />
            {summary.data.fee_dues != null && <Stat label="Fee dues" value={money(summary.data.fee_dues)} tone={Number(summary.data.fee_dues) > 0 ? "warn" : "good"} />}
            <Stat label="Achievements" value={summary.data.achievements_count} />
          </div>
        )}
        <Tabs value={tab} onChange={setTab} tabs={[{ id: "profile", label: "Profile" }, { id: "guardians", label: "Guardians" }, { id: "enrollment", label: "Class & history" }, { id: "documents", label: "Documents" }]} />
        {tab === "profile" && <ProfileTab s={s} />}
        {tab === "guardians" && <GuardiansTab studentId={id} guardians={s.guardians} />}
        {tab === "enrollment" && <EnrollmentTab studentId={id} current={s.current_enrollment} active={s.status === "active"} />}
        {tab === "documents" && <DocumentsTab studentId={id} />}
        <Modal wide title="Edit student" open={modal === "edit"} onClose={() => setModal(null)}>{modal === "edit" && <EditForm s={s} onDone={() => setModal(null)} />}</Modal>
        <Modal title="Change status" open={modal === "status"} onClose={() => setModal(null)}>{modal === "status" && <StatusForm s={s} onDone={() => setModal(null)} />}</Modal>
      </>
    )}</Loading>
  );
}
