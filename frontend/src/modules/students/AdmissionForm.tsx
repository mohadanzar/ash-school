import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { PageHeader, Section } from "@/components/ui";
import { Checkbox, SelectInput, TextArea, TextInput, opts, useAction, useToast } from "@/components/kit";
import { useSections, sectionLabel, nn } from "../administration/lookups";
import { FormActions } from "../administration/shared";
import { useQueryClient } from "@tanstack/react-query";

export const RELATIONS = ["mother", "father", "guardian", "grandparent", "other"].map((r) => ({ value: r, label: r[0].toUpperCase() + r.slice(1) }));
export const GENDERS = [{ value: "male", label: "Male" }, { value: "female", label: "Female" }, { value: "other", label: "Other" }];

export interface GuardianDraft {
  first_name: string; last_name: string; phone: string; alternate_phone: string; email: string; occupation: string; address: string;
  relationship: string; is_primary: boolean; is_emergency_contact: boolean; can_pickup: boolean; has_fee_responsibility: boolean;
}
export const blankGuardian = (primary = false): GuardianDraft => ({
  first_name: "", last_name: "", phone: "", alternate_phone: "", email: "", occupation: "", address: "",
  relationship: "mother", is_primary: primary, is_emergency_contact: false, can_pickup: true, has_fee_responsibility: primary,
});
export const guardianPayload = (g: GuardianDraft) => ({
  first_name: g.first_name.trim(), last_name: g.last_name.trim(), phone: g.phone.trim(), alternate_phone: nn(g.alternate_phone), email: nn(g.email),
  occupation: nn(g.occupation), address: nn(g.address), relationship: g.relationship, is_primary: g.is_primary,
  is_emergency_contact: g.is_emergency_contact, can_pickup: g.can_pickup, has_fee_responsibility: g.has_fee_responsibility,
});

export function GuardianFields({ g, set }: { g: GuardianDraft; set: (p: Partial<GuardianDraft>) => void }) {
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <TextInput label="First name" required value={g.first_name} onChange={(v) => set({ first_name: v })} />
        <TextInput label="Last name" required value={g.last_name} onChange={(v) => set({ last_name: v })} />
        <SelectInput label="Relationship" value={g.relationship} onChange={(v) => set({ relationship: v })} options={RELATIONS} />
        <TextInput label="Phone" required value={g.phone} onChange={(v) => set({ phone: v })} />
        <TextInput label="Alternate phone" value={g.alternate_phone} onChange={(v) => set({ alternate_phone: v })} />
        <TextInput label="Email" type="email" value={g.email} onChange={(v) => set({ email: v })} />
        <TextInput label="Occupation" value={g.occupation} onChange={(v) => set({ occupation: v })} />
        <div className="sm:col-span-2"><TextInput label="Address" value={g.address} onChange={(v) => set({ address: v })} /></div>
      </div>
      <div className="flex flex-wrap gap-4">
        <Checkbox label="Primary contact" checked={g.is_primary} onChange={(v) => set({ is_primary: v })} />
        <Checkbox label="Emergency contact" checked={g.is_emergency_contact} onChange={(v) => set({ is_emergency_contact: v })} />
        <Checkbox label="Can pick up" checked={g.can_pickup} onChange={(v) => set({ can_pickup: v })} />
        <Checkbox label="Fee responsibility" checked={g.has_fee_responsibility} onChange={(v) => set({ has_fee_responsibility: v })} />
      </div>
    </div>
  );
}

export default function AdmissionForm() {
  const nav = useNavigate();
  const run = useAction();
  const toast = useToast();
  const qc = useQueryClient();
  const sections = useSections();
  const [f, setF] = useState({
    first_name: "", middle_name: "", last_name: "", gender: "", date_of_birth: "", admission_number: "", admission_date: "",
    section_id: "", roll_number: "", blood_group: "", religion: "", community: "", nationality: "", mother_tongue: "", aadhaar_number: "",
    address_line1: "", address_line2: "", city: "", state: "", postal_code: "", medical_conditions: "", allergies: "", special_needs: "",
    emergency_contact_name: "", emergency_contact_phone: "", transport_required: false,
  });
  const [gs, setGs] = useState<GuardianDraft[]>([blankGuardian(true)]);
  const [busy, setBusy] = useState(false);
  const up = (p: Partial<typeof f>) => setF((s) => ({ ...s, ...p }));
  const t = (k: keyof typeof f, label: string, extra: { type?: string; required?: boolean; hint?: string } = {}) =>
    <TextInput label={label} value={f[k] as string} onChange={(v) => up({ [k]: v })} {...extra} />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (f.aadhaar_number && !/^\d{12}$/.test(f.aadhaar_number)) { toast("Aadhaar number must be 12 digits", "err"); return; }
    if (gs.filter((g) => g.is_primary).length > 1) { toast("Only one guardian can be the primary contact", "err"); return; }
    const body = {
      first_name: f.first_name.trim(), last_name: f.last_name.trim(), gender: f.gender, date_of_birth: f.date_of_birth,
      middle_name: nn(f.middle_name), admission_number: nn(f.admission_number), admission_date: nn(f.admission_date),
      section_id: nn(f.section_id), roll_number: f.roll_number ? Number(f.roll_number) : null,
      blood_group: nn(f.blood_group), religion: nn(f.religion), community: nn(f.community), nationality: nn(f.nationality),
      mother_tongue: nn(f.mother_tongue), aadhaar_number: nn(f.aadhaar_number), address_line1: nn(f.address_line1), address_line2: nn(f.address_line2),
      city: nn(f.city), state: nn(f.state), postal_code: nn(f.postal_code), medical_conditions: nn(f.medical_conditions), allergies: nn(f.allergies),
      special_needs: nn(f.special_needs), emergency_contact_name: nn(f.emergency_contact_name), emergency_contact_phone: nn(f.emergency_contact_phone),
      transport_required: f.transport_required, guardians: gs.map(guardianPayload),
    };
    setBusy(true);
    let id = "";
    const ok = await run(async () => { id = (await api.post("/students", body)).data.id; }, "Student admitted");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["students"] }); nav(`/students/${id}`); }
  };

  return (
    <form onSubmit={submit}>
      <PageHeader title="Admit student" subtitle="Register a new student with guardians and, optionally, a class." actions={<Link to="/students" className="btn-ghost">Back to list</Link>} />
      <div className="space-y-4">
        <Section title="Student">
          <div className="grid gap-3 sm:grid-cols-3">
            {t("first_name", "First name", { required: true })}{t("middle_name", "Middle name")}{t("last_name", "Last name", { required: true })}
            <SelectInput label="Gender" required value={f.gender} onChange={(v) => up({ gender: v })} options={GENDERS} />
            {t("date_of_birth", "Date of birth", { type: "date", required: true })}
            {t("blood_group", "Blood group")}
            {t("nationality", "Nationality")}{t("religion", "Religion")}{t("community", "Community")}
            {t("mother_tongue", "Mother tongue")}
            {t("aadhaar_number", "Aadhaar number", { hint: "12 digits, stored encrypted" })}
          </div>
        </Section>
        <Section title="Admission">
          <div className="grid gap-3 sm:grid-cols-4">
            {t("admission_number", "Admission number", { hint: "Leave blank to auto-generate" })}
            {t("admission_date", "Admission date", { type: "date", hint: "Defaults to today" })}
            <SelectInput label="Class (current year)" value={f.section_id} onChange={(v) => up({ section_id: v })} placeholder="Allocate later"
              options={opts(sections.data?.items, (s) => s.id, (s) => `${sectionLabel(s)} (${s.strength}/${s.capacity})`)} />
            {t("roll_number", "Roll number", { type: "number", hint: "Auto if blank" })}
          </div>
        </Section>
        <Section title="Address & emergency contact">
          <div className="grid gap-3 sm:grid-cols-3">
            {t("address_line1", "Address line 1")}{t("address_line2", "Address line 2")}{t("city", "City")}
            {t("state", "State")}{t("postal_code", "Postal code")}<div />
            {t("emergency_contact_name", "Emergency contact name")}{t("emergency_contact_phone", "Emergency contact phone")}
            <div className="flex items-end pb-2"><Checkbox label="Needs school transport" checked={f.transport_required} onChange={(v) => up({ transport_required: v })} /></div>
          </div>
        </Section>
        <Section title="Health">
          <div className="grid gap-3 sm:grid-cols-3">
            <TextArea label="Medical conditions" value={f.medical_conditions} onChange={(v) => up({ medical_conditions: v })} />
            <TextArea label="Allergies" value={f.allergies} onChange={(v) => up({ allergies: v })} />
            <TextArea label="Special needs" value={f.special_needs} onChange={(v) => up({ special_needs: v })} />
          </div>
        </Section>
        <Section title="Guardians" action={<button type="button" className="btn-ghost !py-1" onClick={() => setGs([...gs, blankGuardian()])}><Plus className="h-4 w-4" /> Add guardian</button>}>
          <div className="space-y-5">
            {gs.map((g, i) => (
              <div key={i} className="rounded-lg border border-black/10 p-4">
                <div className="mb-3 flex items-center justify-between text-sm font-medium">Guardian {i + 1}
                  {gs.length > 1 && <button type="button" className="btn-ghost !px-2 !py-1 text-red-600" onClick={() => setGs(gs.filter((_, j) => j !== i))} aria-label="Remove"><Trash2 className="h-4 w-4" /></button>}
                </div>
                <GuardianFields g={g} set={(p) => setGs(gs.map((x, j) => (j === i ? { ...x, ...p } : x)))} />
              </div>
            ))}
          </div>
          <p className="mt-2 text-xs text-ink-faint">A guardian with an existing phone number or email is linked to the existing family record.</p>
        </Section>
        <FormActions busy={busy} label="Admit student" onCancel={() => nav("/students")} />
      </div>
    </form>
  );
}
