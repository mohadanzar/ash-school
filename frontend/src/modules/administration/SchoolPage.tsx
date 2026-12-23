import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Loading, TextInput, useAction, useGet } from "@/components/kit";
import { FormActions } from "./shared";

type School = Record<string, string | number | null>;
const FIELDS: { key: string; label: string; type?: string; required?: boolean }[] = [
  { key: "name", label: "School name", required: true }, { key: "code", label: "School code" },
  { key: "principal_name", label: "Principal" }, { key: "affiliation_board", label: "Affiliation board" },
  { key: "affiliation_number", label: "Affiliation number" }, { key: "phone", label: "Phone" },
  { key: "email", label: "Email", type: "email" }, { key: "website", label: "Website" },
  { key: "address_line1", label: "Address line 1" }, { key: "address_line2", label: "Address line 2" },
  { key: "city", label: "City" }, { key: "state", label: "State" }, { key: "postal_code", label: "Postal code" },
  { key: "country", label: "Country" }, { key: "timezone", label: "Timezone" }, { key: "currency", label: "Currency" },
  { key: "receipt_prefix", label: "Receipt prefix" }, { key: "admission_prefix", label: "Admission number prefix" },
];

function SchoolForm({ school, editable }: { school: School; editable: boolean }) {
  const [form, setForm] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  useEffect(() => { setForm(Object.fromEntries(FIELDS.map((f) => [f.key, String(school[f.key] ?? "")]))); }, [school]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body: Record<string, string> = {};
    for (const f of FIELDS) if (form[f.key] !== String(school[f.key] ?? "")) body[f.key] = form[f.key];
    if (Object.keys(body).length === 0) return;
    setBusy(true);
    const ok = await run(() => api.put("/school", body), "School profile updated");
    setBusy(false);
    if (ok) qc.invalidateQueries({ queryKey: ["school"] });
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <fieldset disabled={!editable} className="grid gap-4 sm:grid-cols-2">
        {FIELDS.map((f) => <TextInput key={f.key} label={f.label} type={f.type} required={f.required} value={form[f.key]} onChange={(v) => setForm((s) => ({ ...s, [f.key]: v }))} />)}
      </fieldset>
      {editable ? <FormActions busy={busy} /> : <p className="text-xs text-ink-faint">You do not have permission to edit the school profile.</p>}
    </form>
  );
}

export default function SchoolPage() {
  const { can } = useAuth();
  const q = useGet<School>(["school"], "/school");
  return (
    <>
      <PageHeader title="School profile" subtitle="Name, contact details and numbering prefixes used across the ERP." />
      <Section title="Details"><Loading q={q}>{(s) => <SchoolForm school={s} editable={can("school:update")} />}</Loading></Section>
    </>
  );
}
